"""Turns the two trajectory formats the agents write into one list of steps.

- MCP agents: one line per turn, with the reply and each tool's result.
- Browser and desktop agents: a line per event. A decision line holds the reply
  and results; observation lines map an observation id to its screenshot.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from dashboard.json_values import (
    nested_value,
    number_or_none,
    parse_json,
    readable_text,
    shorten_texts,
    text_or_none,
    time_or_none,
)
from dashboard.models import Step, TokenUsage, ToolCall, TrialFile
from dashboard.step_outcome import read_outcome, read_screen_action

START_EVENTS = {"attempt", "agent_attempt"}
DECISION_EVENTS = {"decision", "agent_decision"}

FindScreenshot = Callable[[str], TrialFile | None]


@dataclass
class Trajectory:
    steps: list[Step] = field(default_factory=list)
    instruction: str | None = None
    attempt_id: str | None = None
    mentions_screenshots: bool = False
    has_unreadable_lines: bool = False
    reasoning_tokens: int | None = None


def read_trajectory(path: Path, find_screenshot: FindScreenshot) -> Trajectory:
    """Read a trajectory file; find_screenshot locates an image by its file name."""
    events, has_unreadable_lines = _read_events(path)
    screenshots = _Screenshots(find_screenshot)
    trajectory = Trajectory(has_unreadable_lines=has_unreadable_lines)
    for event in events:
        event_kind = event.get("event")
        if event_kind in START_EVENTS:
            trajectory.instruction = text_or_none(event.get("instruction"))
            trajectory.attempt_id = text_or_none(event.get("attempt_id"))
        elif event_kind == "observation":
            screenshots.record(event)
        elif event_kind in DECISION_EVENTS or "reply" in event:
            before, after = screenshots.around_decision(event)
            step_number = len(trajectory.steps) + 1
            trajectory.steps.append(_build_step(event, step_number, before, after))
            reasoning_tokens = number_or_none(
                nested_value(
                    event,
                    *("provider_call", "usage", "completion_tokens_details"),
                    "reasoning_tokens",
                )
            )
            if reasoning_tokens is not None:
                trajectory.reasoning_tokens = (trajectory.reasoning_tokens or 0) + int(
                    reasoning_tokens
                )
    trajectory.mentions_screenshots = bool(screenshots.file_names)
    return trajectory


def _read_events(path: Path) -> tuple[list[dict[str, Any]], bool]:
    """The JSON objects in a JSONL file, and whether any line was unreadable."""
    events: list[dict[str, Any]] = []
    has_unreadable_lines = False
    for line in path.read_bytes().splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            event = None
        if isinstance(event, dict):
            events.append(event)
        else:
            has_unreadable_lines = True
    return events, has_unreadable_lines


class _Screenshots:
    """Works out which screenshots belong before and after each decision."""

    def __init__(self, find_screenshot: FindScreenshot) -> None:
        self.find_screenshot = find_screenshot
        self.file_names: dict[str, str] = {}  # by observation id
        self.last_seen_id: str | None = None

    def record(self, observation: dict[str, Any]) -> None:
        observation_id = text_or_none(observation.get("observation_id"))
        file_name = text_or_none(observation.get("image"))
        if observation_id is not None and file_name is not None:
            self.file_names[observation_id] = file_name
            self.last_seen_id = self.last_seen_id or observation_id

    def around_decision(
        self, decision: dict[str, Any]
    ) -> tuple[TrialFile | None, TrialFile | None]:
        requested_ids = decision.get("image_observations")
        if not isinstance(requested_ids, list):
            return (
                self._find(decision.get("observation_id")),
                self._find(decision.get("next_observation_id")),
            )
        # The browser-code agent asks for screenshots only when it wants them, so
        # what it last saw may be several steps old.
        before_id = self.last_seen_id
        after_id = text_or_none(requested_ids[-1]) if requested_ids else None
        self.last_seen_id = after_id or before_id
        return self._find(before_id), self._find(after_id)

    def _find(self, observation_id: Any) -> TrialFile | None:
        file_name = self.file_names.get(text_or_none(observation_id) or "")
        return self.find_screenshot(file_name) if file_name else None


def _build_step(
    event: dict[str, Any],
    step_number: int,
    screenshot_before: TrialFile | None,
    screenshot_after: TrialFile | None,
) -> Step:
    terminal_error = event.get("terminal_error")
    outcome, problem = read_outcome(event)
    return Step(
        number=step_number,
        started_at=time_or_none(event.get("started_at")),
        action=read_screen_action(event),
        outcome=outcome,
        problem=problem,
        screen_change=None,
        had_no_effect=False,
        provider_seconds=number_or_none(event.get("provider_seconds")),
        tool_seconds=_read_tool_seconds(event),
        provider=text_or_none(nested_value(event, "provider_call", "provider")),
        tokens=_read_tokens(event),
        message=text_or_none(nested_value(event, "reply", "content")),
        reasoning=text_or_none(nested_value(event, "reply", "reasoning")),
        tool_calls=_read_tool_calls(event),
        screenshot_before=screenshot_before,
        screenshot_after=screenshot_after,
        duration_seconds=number_or_none(event.get("duration_seconds")),
        cost_usd=number_or_none(nested_value(event, "provider_call", "usage", "cost")),
        terminal_error=None
        if terminal_error is None
        else readable_text(terminal_error),
    )


def _read_tool_calls(event: dict[str, Any]) -> list[ToolCall]:
    requested_calls = nested_value(event, "reply", "tool_calls")
    if not isinstance(requested_calls, list):
        return []
    results = _read_tool_results(event)
    call_seconds = event.get("tool_seconds")
    if not isinstance(call_seconds, list):
        # Without a time for each call, only a call on its own can be timed.
        call_seconds = [_read_tool_seconds(event)] if len(requested_calls) == 1 else []
    return [
        ToolCall(
            tool_name=text_or_none(nested_value(call, "function", "name"))
            or "unknown tool",
            arguments=_read_payload(nested_value(call, "function", "arguments")),
            has_result=call_index < len(results),
            result=_read_payload(results[call_index])
            if call_index < len(results)
            else None,
            seconds=number_or_none(call_seconds[call_index])
            if call_index < len(call_seconds)
            else None,
        )
        for call_index, call in enumerate(requested_calls)
    ]


def _read_tool_seconds(event: dict[str, Any]) -> float | None:
    """The desktop agent only saves the whole step and the model's part of it."""
    execution_seconds = number_or_none(event.get("execution_seconds"))
    if execution_seconds is not None:
        return execution_seconds
    whole_step = number_or_none(event.get("duration_seconds"))
    model_part = number_or_none(event.get("provider_seconds"))
    if whole_step is None or model_part is None:
        return None
    return max(0, whole_step - model_part)


def _read_tokens(event: dict[str, Any]) -> TokenUsage | None:
    usage = nested_value(event, "provider_call", "usage")
    input_tokens = number_or_none(nested_value(usage, "prompt_tokens"))
    output_tokens = number_or_none(nested_value(usage, "completion_tokens"))
    if input_tokens is None or output_tokens is None:
        return None
    cached = nested_value(usage, "prompt_tokens_details", "cached_tokens")
    return TokenUsage(
        input=int(input_tokens),
        cached=int(number_or_none(cached) or 0),
        output=int(output_tokens),
    )


def _read_payload(value: Any) -> Any:
    return shorten_texts(parse_json(value))


def _read_tool_results(event: dict[str, Any]) -> list[Any]:
    """Results in call order: both formats keep one slot per call."""
    mcp_results = event.get("results")
    if isinstance(mcp_results, list):
        return mcp_results
    tool_messages = event.get("tool_results")
    if isinstance(tool_messages, list):
        return [nested_value(message, "content") for message in tool_messages]
    return []
