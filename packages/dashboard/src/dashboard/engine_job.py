"""Adds up the attempts of one engine job: how they ended and where their time went."""

from collections import defaultdict
from collections.abc import Iterable
from datetime import datetime
from statistics import median, quantiles

from dashboard.attempt_timeline import STEPS
from dashboard.engine_models import (
    AttemptStage,
    AttemptStatus,
    AttemptSummary,
    AttemptTimeline,
    EngineJobReport,
    StepSummary,
)
from dashboard.engine_queue import QueueRow

GRADED = {AttemptStatus.SUCCEEDED, AttemptStatus.TASK_FAILED}
BROKEN_WORLD = {
    AttemptStatus.SETUP_ERROR,
    AttemptStatus.VERIFICATION_ERROR,
    AttemptStatus.INTERRUPTED,
}
NOT_MEASURED = "Not measured"
FEWEST_FOR_PERCENTILE = 10


def measure_job(
    rows: list[QueueRow],
    attempts: list[AttemptSummary],
    timelines: list[AttemptTimeline],
) -> EngineJobReport:
    graded = sum(row.status in GRADED for row in rows)
    return EngineJobReport(
        working_share=measure_working_share(timelines),
        steps=summarize_steps(timelines),
        graded=graded,
        graded_per_hour=_measure_rate(graded, rows),
        most_running=count_most_running(rows),
        broken_worlds=sum(row.status in BROKEN_WORLD for row in rows),
        attempts=attempts,
    )


def measure_working_share(timelines: Iterable[AttemptTimeline]) -> float | None:
    """The part of the time in which the agent was working.

    That is the seconds from its first turn to its last, divided by the seconds from
    leaving the queue to the end, over all finished attempts together. An attempt
    that broke before the first turn counts as no work. An agent that saves no turns is
    left out, because nobody knows how long it worked.
    """
    working_seconds = total_seconds = 0.0
    for timeline in timelines:
        if timeline.total_seconds is None or not timeline.saves_turns:
            continue
        total_seconds += timeline.total_seconds
        working_seconds += sum(
            stage.seconds or 0
            for stage in timeline.stages
            if stage.name is AttemptStage.AGENT_WORKS
        )
    return working_seconds / total_seconds if total_seconds else None


def summarize_steps(timelines: Iterable[AttemptTimeline]) -> list[StepSummary]:
    """In the order they happen. A step that failed says nothing about how long it takes,
    and neither does an attempt that is still running or did not save its steps."""
    seconds: dict[tuple[AttemptStage, str], list[float]] = defaultdict(list)
    for timeline in timelines:
        if timeline.total_seconds is None or not timeline.has_steps:
            continue
        for stage in timeline.stages:
            for step in stage.steps:
                if not step.has_failed:
                    seconds[stage.name, step.name].append(step.seconds)
            if stage.unmeasured_seconds:
                seconds[stage.name, NOT_MEASURED].append(stage.unmeasured_seconds)
    in_order = [
        *STEPS.values(),
        *((stage, NOT_MEASURED) for stage in AttemptStage),
    ]
    stages = list(AttemptStage)
    return [
        _summarize_step(stage, name, seconds[stage, name])
        for stage, name in sorted(in_order, key=lambda step: stages.index(step[0]))
        if (stage, name) in seconds
    ]


def _summarize_step(
    stage: AttemptStage, name: str, seconds: list[float]
) -> StepSummary:
    has_enough = len(seconds) >= FEWEST_FOR_PERCENTILE
    return StepSummary(
        stage=stage,
        name=name,
        attempts=len(seconds),
        median_seconds=median(seconds),
        slow_seconds=quantiles(seconds, n=10, method="inclusive")[-1]
        if has_enough
        else max(seconds),
        is_percentile=has_enough,
    )


def _measure_rate(graded: int, rows: list[QueueRow]) -> float | None:
    """Per hour, from the first attempt that left the queue to the last that ended."""
    starts = [row.started_at for row in rows if row.started_at]
    ends = [row.finished_at for row in rows if row.started_at and row.finished_at]
    if not ends or max(ends) <= min(starts):
        return None
    return graded / ((max(ends) - min(starts)).total_seconds() / 3600)


def count_most_running(rows: list[QueueRow]) -> int:
    changes: list[tuple[datetime, int]] = []
    for row in rows:
        if row.started_at:
            changes.append((row.started_at, 1))
            if row.finished_at:
                changes.append((row.finished_at, -1))
    running = most = 0
    for _, change in sorted(changes):  # an end comes before a start at the same time
        running += change
        most = max(most, running)
    return most
