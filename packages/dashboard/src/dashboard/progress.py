"""Reads a run's stages from progress.jsonl, where each one is written as it starts."""

from collections import defaultdict
from datetime import datetime
from itertools import pairwise
from pathlib import Path

from dashboard.files import read_json_lines
from dashboard.json_values import time_or_none
from dashboard.models import Stage, StageTime

STAGES_BY_EVENT = {
    "start": Stage.STARTING,
    "environment-start": Stage.STARTING,
    "agent-start": Stage.AGENT,
    "agent-end": Stage.GRADING,
    "verification-start": Stage.GRADING,
}

STAGE_NAMES = {
    Stage.STARTING: "Start environment",
    Stage.AGENT: "Agent works",
    Stage.GRADING: "Grade",
}


def read_stage(trial_folder: Path) -> Stage | None:
    events = read_json_lines(trial_folder / "progress.jsonl")
    return STAGES_BY_EVENT.get(str(events[-1].get("event"))) if events else None


def read_stage_times(folder: Path, finished_at: datetime | None) -> list[StageTime]:
    """How long each stage took. One that has not ended yet is left out."""
    moments = [
        (STAGES_BY_EVENT.get(str(event.get("event"))), at)
        for event in read_json_lines(folder / "progress.jsonl")
        if (at := time_or_none(event.get("at")))
    ]
    if finished_at:
        moments.append((None, finished_at))
    seconds: dict[Stage, float] = defaultdict(float)
    for (stage, started_at), (_, ended_at) in pairwise(moments):
        if stage:
            seconds[stage] += (ended_at - started_at).total_seconds()
    return [
        StageTime(name=STAGE_NAMES[stage], seconds=duration)
        for stage, duration in seconds.items()
    ]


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
