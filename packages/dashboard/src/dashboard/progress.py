"""Reads which stage a run is in from progress.jsonl, where each one is written as it starts."""

from datetime import datetime
from pathlib import Path

from dashboard.files import read_json_lines
from dashboard.json_values import time_or_none
from dashboard.models import Stage

STAGES_BY_EVENT = {
    "start": Stage.STARTING,
    "environment-start": Stage.STARTING,
    "agent-start": Stage.AGENT,
    "agent-end": Stage.GRADING,
    "verification-start": Stage.GRADING,
}


def read_stage(trial_folder: Path) -> Stage | None:
    events = read_json_lines(trial_folder / "progress.jsonl")
    return STAGES_BY_EVENT.get(str(events[-1].get("event"))) if events else None


def read_start_time(trial_folder: Path) -> datetime | None:
    """When a trial without a result began. Harbor writes its config first."""
    events = read_json_lines(trial_folder / "progress.jsonl")
    if events:
        return time_or_none(events[0].get("at"))
    try:
        written_at = (trial_folder / "config.json").stat().st_mtime
    except OSError:
        return None
    return datetime.fromtimestamp(written_at).astimezone()
