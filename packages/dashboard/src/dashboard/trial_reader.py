"""Reads one Harbor trial folder."""

import tomllib
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from dashboard.evidence import Evidence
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
    time_or_none,
)
from dashboard.models import (
    JobState,
    RecordedException,
    TokenUsage,
    TrialDetail,
    TrialFile,
    TrialStatus,
    TrialSummary,
)
from dashboard.progress import read_stage, read_start_time
from dashboard.script_checks import ended_as_expected
from dashboard.status import classify_trial
from dashboard.trajectory import Trajectory

AGENTS_WITHOUT_MODEL = {"nop", "oracle"}  # built into Harbor


def read_trial_summary(trial_folder: Path, job_state: JobState) -> TrialSummary:
    """Kept in memory until the result file changes, since a page may need them all."""
    try:
        result_changed_at = (trial_folder / "result.json").stat().st_mtime_ns
    except OSError:
        return _build_trial_summary(trial_folder, job_state)
    return _recall_trial_summary(trial_folder, job_state, result_changed_at)


@lru_cache(maxsize=10_000)
def _recall_trial_summary(
    trial_folder: Path, job_state: JobState, _result_changed_at: int
) -> TrialSummary:
    return _build_trial_summary(trial_folder, job_state)


def _build_trial_summary(trial_folder: Path, job_state: JobState) -> TrialSummary:
    result = read_json_object(trial_folder / "result.json")
    config = nested_value(result, "config") or read_json_object(
        trial_folder / "config.json"
    )
    status, status_reason = classify_trial(result, job_state)
    is_running = status is TrialStatus.RUNNING
    started_at = time_or_none(nested_value(result, "started_at"))
    if started_at is None:
        started_at = read_start_time(trial_folder)
    finished_at = time_or_none(nested_value(result, "finished_at"))
    script = _read_script_name(config)
    return TrialSummary(
        name=trial_folder.name,
        task=text_or_none(nested_value(result, "task_name"))
        or _read_task_name(config)
        or trial_folder.name.rpartition("__")[0],
        agent=text_or_none(nested_value(result, "agent_info", "name"))
        or text_or_none(nested_value(config, "agent", "import_path"))
        or text_or_none(nested_value(config, "agent", "name"))
        or "unknown",
        model=text_or_none(nested_value(config, "agent", "model_name")),
        script=script,
        was_expected=ended_as_expected(script, status),
        status=status,
        status_reason=status_reason,
        reward=number_or_none(
            nested_value(result, "verifier_result", "rewards", "reward")
        ),
        cost_usd=number_or_none(nested_value(result, "agent_result", "cost_usd")),
        started_at=started_at,
        duration_seconds=(finished_at - started_at).total_seconds()
        if started_at and finished_at
        else None,
        turns=_read_turns(result),
        tokens=_read_tokens(result),
        stage=read_stage(trial_folder) if is_running else None,
    )


def _read_turns(result: dict[str, Any] | None) -> int | None:
    metadata = nested_value(result, "agent_result", "metadata")
    turns = number_or_none(nested_value(metadata, "turns"))
    if turns is None:
        turns = number_or_none(nested_value(metadata, "decisions"))
    return None if turns is None else int(turns)


def _read_tokens(result: dict[str, Any] | None) -> TokenUsage | None:
    usage = nested_value(result, "agent_result")
    input_tokens = number_or_none(nested_value(usage, "n_input_tokens"))
    output_tokens = number_or_none(nested_value(usage, "n_output_tokens"))
    if input_tokens is None or output_tokens is None:
        return None
    cached_tokens = number_or_none(nested_value(usage, "n_cache_tokens"))
    return TokenUsage(
        input=int(input_tokens),
        cached=int(cached_tokens or 0),
        output=int(output_tokens),
    )


def read_trial_detail(
    trial_folder: Path, job_id: str, job_state: JobState, evidence: Evidence
) -> TrialDetail:
    result = read_json_object(trial_folder / "result.json")
    agent_metadata = nested_value(result, "agent_result", "metadata")
    return TrialDetail(
        **read_trial_summary(trial_folder, job_state).model_dump(),
        job_id=job_id,
        job_name=trial_folder.parent.name,
        instruction=evidence.trajectory.instruction,
        stop_reason=text_or_none(nested_value(agent_metadata, "stop_reason"))
        or text_or_none(nested_value(agent_metadata, "stop")),
        rewards=_read_rewards(result),
        file_check=_read_file_check(trial_folder),
        verifier_output=_read_verifier_output(trial_folder),
        exception=_read_exception(result),
        step_count=len(evidence.trajectory.steps),
        screenshots=_screenshot_availability(evidence.trajectory),
        files=_list_trial_files(trial_folder, evidence.attempt_folder),
    )


def _read_task_name(config: Any) -> str | None:
    """The task's own name, which Harbor only copies into a finished result."""
    task_path = text_or_none(nested_value(config, "task", "path"))
    if task_path is None:
        return None
    try:
        task = tomllib.loads((Path(task_path) / "task.toml").read_text())
    except (OSError, ValueError):
        return None
    return text_or_none(nested_value(task, "task", "name"))


def _read_script_name(config: Any) -> str | None:
    """What a run without a model did, such as "bad/wrong_ticket"; None for a model."""
    agent = nested_value(config, "agent")
    agent_name = nested_value(agent, "name")
    if agent_name in AGENTS_WITHOUT_MODEL:
        return str(agent_name)
    script = nested_value(agent, "kwargs", "script")
    if isinstance(script, dict):  # one script for each task
        task_path = text_or_none(nested_value(config, "task", "path")) or ""
        script = script.get(Path(task_path).name) or "scripted"
    if not isinstance(script, str):
        return None
    script_path = Path(script).with_suffix("")
    if "evals" not in script_path.parts:
        return script_path.name
    return script_path.as_posix().rpartition("evals/")[2]


def _read_rewards(result: dict[str, Any] | None) -> dict[str, float] | None:
    recorded_rewards = nested_value(result, "verifier_result", "rewards")
    if not isinstance(recorded_rewards, dict):
        return None
    return {
        reward_name: reward
        for reward_name, recorded_value in recorded_rewards.items()
        if (reward := number_or_none(recorded_value)) is not None
    }


def _read_file_check(trial_folder: Path) -> str | None:
    """The desktop grader lists the files it found missing, extra or changed."""
    agent_summary = read_json_object(trial_folder / "agent/desktop/summary.json")
    file_check = nested_value(agent_summary, "grade")
    return None if file_check is None else readable_text(file_check)


def _read_verifier_output(trial_folder: Path) -> str | None:
    output_file = find_file_inside(trial_folder, "verifier/test-stdout.txt")
    if output_file is None:
        return None
    return text_or_none(output_file.read_text(errors="replace"))


def read_script_log(trial_folder: Path) -> str:
    log_file = find_file_inside(trial_folder, "agent/script.txt")
    return log_file.read_text(errors="replace") if log_file else ""


def _read_exception(result: dict[str, Any] | None) -> RecordedException | None:
    exception_info = nested_value(result, "exception_info")
    exception_type = text_or_none(nested_value(exception_info, "exception_type"))
    if exception_type is None:
        return None
    message = text_or_none(nested_value(exception_info, "exception_message"))
    return RecordedException(type=exception_type, message=message or "")


def _screenshot_availability(
    trajectory: Trajectory,
) -> Literal["none", "available", "missing"]:
    if any(
        step.screenshot_before or step.screenshot_after for step in trajectory.steps
    ):
        return "available"
    return "missing" if trajectory.mentions_screenshots else "none"


def _list_trial_files(
    trial_folder: Path, attempt_folder: Path | None
) -> list[TrialFile]:
    trial_files = [
        TrialFile(folder="trial", path=path)
        for path in list_files_except_images(trial_folder)
    ]
    if attempt_folder is None:
        return trial_files
    return trial_files + [
        TrialFile(folder="attempt", path=path)
        for path in list_files_except_images(attempt_folder)
    ]
