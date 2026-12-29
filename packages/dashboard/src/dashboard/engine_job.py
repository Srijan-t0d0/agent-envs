"""Adds up the attempts of one engine job: how they ended and where their time went."""

from collections import defaultdict
from collections.abc import Iterable
from datetime import datetime

from dashboard.attempt_records import AttemptRecord
from dashboard.attempt_timeline import STEPS
from dashboard.engine_job_models import (
    EngineJobReport,
    JobWindow,
    StageTotal,
    StepSummary,
)
from dashboard.engine_models import (
    AttemptStage,
    AttemptStatus,
    AttemptSummary,
    AttemptTimeline,
)
from dashboard.engine_queue import QueueRow
from dashboard.job_cost import estimate_cost
from dashboard.job_network import summarize_network
from dashboard.job_problems import group_warnings, list_problems
from dashboard.job_waterfall import place_attempts
from dashboard.job_window import count_worlds, find_job_window, has_overlap
from dashboard.machine_report import cut_to_window, report_machines
from dashboard.monitor_files import MonitorFiles
from dashboard.pod_report import summarize_pods
from dashboard.typical_time import describe_typical_time

GRADED = {AttemptStatus.SUCCEEDED, AttemptStatus.TASK_FAILED}
NOT_MEASURED = "Not measured"


def measure_job(
    records: list[AttemptRecord],
    attempts: list[AttemptSummary],
    monitor: MonitorFiles,
    other_rows: list[QueueRow],
    now: datetime,
) -> EngineJobReport:
    """The other rows are those of other jobs."""
    rows = [record.row for record in records]
    timelines = [record.timeline for record in records]
    window = find_job_window(rows, now)
    graded = sum(row.status in GRADED for row in rows)
    worlds = count_worlds(rows, window) if window else []
    samples = cut_to_window(monitor.samples, window) if window else []
    attempt_ids = {row.attempt_id for row in rows}
    return EngineJobReport(
        window=window,
        graded=graded,
        graded_per_hour=_measure_rate(graded, window),
        most_running=max((count.running for count in worlds), default=0),
        working_share=measure_working_share(timelines),
        worlds=worlds,
        waterfall=place_attempts(rows, timelines, window) if window else [],
        stages=add_up_stages(timelines),
        steps=summarize_steps(timelines),
        pods=summarize_pods(
            {record.row.attempt_id: record.timeline.pods for record in records}
        ),
        network=summarize_network(
            {record.row.attempt_id: record.network for record in records}
        ),
        machines=report_machines(samples, window) if window else None,
        cost=estimate_cost(
            samples, monitor.prices, graded, has_overlap(window, other_rows, now)
        )
        if window
        else None,
        warnings=group_warnings(monitor.warnings, attempt_ids, window)
        if window and monitor.warnings is not None
        else None,
        problems=list_problems(rows),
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
        StepSummary(
            stage=stage,
            name=name,
            attempts=len(seconds[stage, name]),
            **describe_typical_time(seconds[stage, name]).model_dump(),
        )
        for stage, name in sorted(in_order, key=lambda step: stages.index(step[0]))
        if (stage, name) in seconds
    ]


def add_up_stages(timelines: Iterable[AttemptTimeline]) -> list[StageTotal]:
    """Over finished attempts, from leaving the queue to the end."""
    seconds: dict[AttemptStage, float] = defaultdict(float)
    for timeline in timelines:
        if timeline.total_seconds is None:
            continue
        for stage in timeline.stages:
            if stage.name is not AttemptStage.QUEUE:
                seconds[stage.name] += stage.seconds or 0
    total = sum(seconds.values())
    return [
        StageTotal(stage=stage, seconds=seconds[stage], share=seconds[stage] / total)
        for stage in AttemptStage
        if seconds[stage] > 0
    ]


def _measure_rate(graded: int, window: JobWindow | None) -> float | None:
    """Unknown until something was graded: at the start of a job that says nothing."""
    if window is None or not graded or not window.seconds:
        return None
    return graded / (window.seconds / 3600)
