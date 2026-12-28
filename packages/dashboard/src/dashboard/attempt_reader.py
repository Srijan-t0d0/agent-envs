"""Describes one engine attempt from its queue row and its folder.

A running attempt has only some of its files, so any of them may be missing.
"""

from pathlib import Path
from typing import Any

from dashboard.attempt_timeline import read_timeline
from dashboard.engine_models import (
    AttemptDetail,
    AttemptPerformance,
    AttemptStatus,
    AttemptSummary,
)
from dashboard.engine_queue import QueueRow
from dashboard.evidence import read_evidence
from dashboard.files import (
    find_file_inside,
    list_files_except_images,
    read_json_object,
)
from dashboard.json_values import (
    nested_value,
    number_or_none,
    readable_text,
    text_or_none,
)
from dashboard.models import RunSetup, Stage
from dashboard.performance import (
    count_providers,
    measure_performance,
    without_secrets,
)
from dashboard.progress import read_stage
from dashboard.totals import add_tokens
from dashboard.trial_reader import screenshot_availability

STAGES_BY_STATE = {
    "setup": Stage.STARTING,
    "execution": Stage.AGENT,
    "verification": Stage.GRADING,
}


def read_attempt_summary(row: QueueRow, folder: Path) -> AttemptSummary:
    is_running = row.status is AttemptStatus.RUNNING
    return AttemptSummary(
        id=row.attempt_id,
        job_id=row.job_id,
        task=row.task_folder.name,
        agent=str(row.agent["kind"]),
        model=text_or_none(row.agent.get("model"))
        or text_or_none(nested_value(row.agent, "model_server", "model")),
        script=_read_script_name(row),
        repeat_index=row.repeat_index,
        retry_of=row.retry_of,
        status=row.status,
        stage=_read_attempt_stage(folder) if is_running else None,
        is_cancel_requested=row.is_cancel_requested,
        created_at=row.created_at,
        started_at=row.started_at,
        duration_seconds=(row.finished_at - row.started_at).total_seconds()
        if row.started_at and row.finished_at
        else None,
        cost_usd=number_or_none(nested_value(row.result, "cost_usd")),
        reward=number_or_none(nested_value(row.result, "reward")),
    )


def read_attempt_detail(row: QueueRow, folder: Path) -> AttemptDetail:
    evidence = read_evidence(folder, [])
    return AttemptDetail(
        **read_attempt_summary(row, folder).model_dump(),
        instruction=_read_text(row.task_folder, "instruction.md"),
        stop_reason=text_or_none(nested_value(row.result, "primary", "stop_reason")),
        problem=_describe_problem(row.result),
        leftovers=_list_leftovers(row.result),
        agent_output=_read_text(folder, "agent/output.txt")
        or _read_text(folder, "logs/agent.txt"),
        grader_output=_read_text(folder, "logs/grader.txt"),
        screenshots=screenshot_availability(evidence.trajectory),
        files=list_files_except_images(folder),
    )


def read_attempt_performance(row: QueueRow, folder: Path) -> AttemptPerformance:
    trajectory = read_evidence(folder, []).trajectory
    summary = read_attempt_summary(row, folder)
    step_tokens = [step.tokens for step in trajectory.steps if step.tokens]
    performance = measure_performance(
        setup=RunSetup(
            agent=summary.agent,
            agent_version=None,
            model=summary.model,
            providers=count_providers(trajectory.steps),
            settings=without_secrets(row.agent),
            task_checksum=None,
        ),
        stages=[],  # the timeline has them, with their steps
        steps=trajectory.steps,
        tokens=add_tokens(step_tokens) if step_tokens else None,
        reasoning_tokens=trajectory.reasoning_tokens,
        cost_usd=summary.cost_usd,
        resources_file=folder / "resources.jsonl",
    )
    return AttemptPerformance(
        **performance.model_dump(),
        timeline=read_timeline(row, folder, trajectory.steps),
    )


def _read_script_name(row: QueueRow) -> str | None:
    script = text_or_none(row.agent.get("script"))
    return Path(script).name if script else None


def _read_attempt_stage(folder: Path) -> Stage | None:
    receipt = read_json_object(folder / "attempt.json")
    return read_stage(folder) or STAGES_BY_STATE.get(
        str(nested_value(receipt, "state"))
    )


def _describe_problem(result: dict[str, Any] | None) -> str | None:
    """Why there is no result, or why the agent's program ended early."""
    primary = nested_value(result, "primary")
    message = nested_value(primary, "message") or nested_value(primary, "error")
    parts = [nested_value(primary, "type"), message]
    if nested_value(result, "grade") is None:
        parts.append(nested_value(result, "verification", "reason"))
    return "\n".join(_describe_part(part) for part in parts if part) or None


def _describe_part(part: Any) -> str:
    """One line, because the page folds a problem down to its last line."""
    if isinstance(part, dict):
        return ", ".join(f"{name}: {value}" for name, value in part.items())
    return readable_text(part)


def _list_leftovers(result: dict[str, Any] | None) -> list[str]:
    cleanup = nested_value(result, "cleanup")
    return [
        _describe_leftover(leftover)
        for kind in ("errors", "residual")
        for leftover in nested_value(cleanup, kind) or []
    ]


def _describe_leftover(leftover: Any) -> str:
    """One line: a name, or what could not be stopped and why."""
    if not isinstance(leftover, dict):
        return readable_text(leftover)
    parts = (leftover.get("resource"), leftover.get("reason") or leftover.get("type"))
    return ": ".join(str(part) for part in parts if part)


def _read_text(folder: Path, relative_path: str) -> str | None:
    file = find_file_inside(folder, relative_path)
    return text_or_none(file.read_text(errors="replace")) if file else None
