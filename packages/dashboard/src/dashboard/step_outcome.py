"""Reads what one step did, and how it ended, from its trajectory event."""

import json
from typing import Any

from dashboard.json_values import nested_value, number_or_none, text_or_none
from dashboard.models import ScreenAction, StepOutcome

SCREEN_TOOL = "computer_action"
FAILED_STATUSES = {"exception", "error", "timeout"}


def read_screen_action(event: dict[str, Any]) -> ScreenAction | None:
    action = event.get("parsed_action") or _requested_action(event)
    pixels = event.get("pixel_coordinates")
    if isinstance(action, dict) and isinstance(pixels, dict):
        action = action | pixels  # some models give positions on another scale
    kind = text_or_none(nested_value(action, "kind"))
    if kind is None:
        return None
    return ScreenAction(
        kind=kind,
        x=_whole_number(nested_value(action, "x")),
        y=_whole_number(nested_value(action, "y")),
        to_x=_whole_number(nested_value(action, "to_x")),
        to_y=_whole_number(nested_value(action, "to_y")),
        text=text_or_none(nested_value(action, "text"))
        or text_or_none(nested_value(action, "key")),
        scroll_steps=_whole_number(nested_value(action, "steps")),
    )


def _requested_action(event: dict[str, Any]) -> dict[str, Any] | None:
    """What a refused reply asked for; the harness only parses actions it accepts."""
    tool_calls = nested_value(event, "reply", "tool_calls")
    if not isinstance(tool_calls, list) or len(tool_calls) != 1:
        return None
    if nested_value(tool_calls[0], "function", "name") != SCREEN_TOOL:
        return None
    try:
        action = json.loads(nested_value(tool_calls[0], "function", "arguments"))
    except (TypeError, ValueError):
        return None
    return action if isinstance(action, dict) else None


def read_outcome(event: dict[str, Any]) -> tuple[StepOutcome, str | None]:
    """How the step ended, and its error text if it was rejected or failed."""
    execution = event.get("execution")
    if isinstance(execution, dict):
        status = text_or_none(execution.get("status"))
        error = text_or_none(execution.get("error"))
        if status == "rejected":
            return StepOutcome.REJECTED, error
        if error is not None or status in FAILED_STATUSES:
            return StepOutcome.FAILED, error or status
        if status in {None, "unknown", "not_dispatched"}:
            return StepOutcome.UNKNOWN, None
        return StepOutcome.DONE, None
    for tool_result in _mcp_results(event):
        error = _mcp_error(tool_result)
        if error is not None:
            return StepOutcome.FAILED, error
    return StepOutcome.DONE, None


def _mcp_results(event: dict[str, Any]) -> list[str]:
    results = event.get("results")
    if not isinstance(results, list):
        return []
    return [result for result in results if isinstance(result, str)]


def _mcp_error(tool_result: str) -> str | None:
    """Our MCP tools say "error: ..." or, like Slack's API, answer {"ok": false}."""
    if tool_result.lower().startswith("error"):
        return tool_result
    try:
        answer = json.loads(tool_result)
    except ValueError:
        return None
    if isinstance(answer, dict) and answer.get("ok") is False:
        return text_or_none(answer.get("error")) or "the tool answered ok: false"
    return None


def _whole_number(value: Any) -> int | None:
    number = number_or_none(value)
    return None if number is None else round(number)
