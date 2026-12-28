"""Write an agent's own log as Harbor's trajectory.json, so `harbor view` shows its steps.

The agents log two shapes, which stay the full record: the MCP loop writes one line per
turn, and the screen agents write one line per event. Harbor's format (ATIF) is a list
of steps, each with a message, tool calls, their results and the tokens they used.
"""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from harbor.models.trajectories import (
    Agent,
    ContentPart,
    FinalMetrics,
    ImageSource,
    Metrics,
    Observation,
    ObservationResult,
    Step,
    ToolCall,
    Trajectory,
)

DECISIONS = {"decision", "agent_decision"}
STARTS = {"attempt", "agent_attempt"}


def write_trajectory(
    log: Path, logs_dir: Path, *, agent: Agent, instruction: str | None
) -> None:
    """Convert log to logs_dir/trajectory.json. Without a finished step, write nothing."""
    if not log.is_file():
        return
    events = list(read_events(log))
    steps = [*opening_steps(events, instruction), *agent_steps(events, log, logs_dir)]
    if not any(step.source == "agent" for step in steps):
        return
    for number, step in enumerate(steps, start=1):
        step.step_id = number
    trajectory = Trajectory(agent=agent, steps=steps, final_metrics=totals(steps))
    (logs_dir / "trajectory.json").write_text(
        json.dumps(trajectory.to_json_dict(), indent=2) + "\n"
    )


def read_events(log: Path) -> Iterator[dict[str, Any]]:
    """The log's lines, without a last one that a killed agent left half written."""
    for line in log.read_text(encoding="utf-8").splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict):
            yield event


def opening_steps(events: list[dict[str, Any]], instruction: str | None) -> list[Step]:
    start = next((event for event in events if event.get("event") in STARTS), {})
    system = start.get("system_prompt")
    task = start.get("instruction") or instruction
    steps = []
    if system:
        steps.append(Step(step_id=1, source="system", message=system))
    if task:
        steps.append(Step(step_id=1, source="user", message=task))
    return steps


def agent_steps(
    events: list[dict[str, Any]], log: Path, logs_dir: Path
) -> Iterator[Step]:
    images = {
        event["observation_id"]: log.parent / event["image"]
        for event in events
        if event.get("event") == "observation" and event.get("image")
    }
    for event in events:
        if event.get("event") not in DECISIONS and "turn" not in event:
            continue
        reply = event.get("reply") or {}
        shown = event.get("image_observations") or [event.get("next_observation_id")]
        screenshots = [
            images[ident].relative_to(logs_dir).as_posix()
            for ident in shown
            # The desktop agent keeps its screenshots outside Harbor's folder.
            if ident in images and images[ident].is_file()
        ]
        calls = [
            tool_call(call, f"{event.get('turn') or event.get('decision')}-{index}")
            for index, call in enumerate(reply.get("tool_calls") or [])
        ]
        call = event.get("provider_call") or {}
        yield Step(
            step_id=1,
            timestamp=event.get("started_at"),
            source="agent",
            model_name=event.get("model"),
            message=reply.get("content") or "",
            reasoning_content=reply.get("reasoning"),
            tool_calls=calls or None,
            observation=observation(event, calls, screenshots),
            metrics=metrics(call.get("usage")),
            extra=extra(event, call),
        )


def tool_call(call: dict[str, Any], fallback_id: str) -> ToolCall:
    function = call.get("function") or {}
    raw = function.get("arguments")
    try:
        arguments = json.loads(raw)
    except (TypeError, ValueError):
        arguments = None
    return ToolCall(
        tool_call_id=call.get("id") or fallback_id,
        function_name=function.get("name") or "unknown",
        # A model can send arguments that are not an object; keep what it sent.
        arguments=arguments if isinstance(arguments, dict) else {"unparsed": raw},
    )


def observation(
    event: dict[str, Any], calls: list[ToolCall], screenshots: list[str]
) -> Observation | None:
    texts = event.get("results")
    if texts is None:
        texts = [reply.get("content") for reply in event.get("tool_results") or []]
    results = [
        ObservationResult(source_call_id=call.tool_call_id, content=text)
        for call, text in zip(calls, texts, strict=False)
    ]
    if screenshots:
        images = [
            ContentPart(
                type="image", source=ImageSource(media_type="image/png", path=path)
            )
            for path in screenshots
        ]
        results.append(ObservationResult(content=images))
    return Observation(results=results) if results else None


def metrics(usage: dict[str, Any] | None) -> Metrics | None:
    if not usage:
        return None
    return Metrics(
        prompt_tokens=usage.get("prompt_tokens"),
        completion_tokens=usage.get("completion_tokens"),
        cached_tokens=(usage.get("prompt_tokens_details") or {}).get("cached_tokens"),
        cost_usd=usage.get("cost"),
    )


def extra(event: dict[str, Any], call: dict[str, Any]) -> dict[str, Any] | None:
    values = {
        "provider": call.get("provider"),
        "provider_seconds": event.get("provider_seconds"),
        "duration_seconds": event.get("duration_seconds"),
        "terminal_error": event.get("terminal_error"),
    }
    return {key: value for key, value in values.items() if value is not None} or None


def totals(steps: list[Step]) -> FinalMetrics:
    """Sums over the agent's steps. One step without a number makes its total unknown."""
    own = [step.metrics for step in steps if step.source == "agent"]

    def total(field: str) -> Any:
        values = [getattr(metric, field, None) for metric in own]
        return None if None in values else sum(values)

    return FinalMetrics(
        total_prompt_tokens=total("prompt_tokens"),
        total_completion_tokens=total("completion_tokens"),
        total_cached_tokens=total("cached_tokens"),
        total_cost_usd=total("cost_usd"),
        total_steps=len(steps),
    )
