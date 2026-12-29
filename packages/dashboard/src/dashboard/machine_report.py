"""Lays out what each machine was measured to do over a job's time."""

from datetime import timedelta
from itertools import pairwise

from dashboard.engine_job_models import (
    ComputerUsage,
    JobWindow,
    MachineMeasure,
    MachineReport,
    MeasureOverTime,
)
from dashboard.monitor_files import ComputerReading, MonitorSample

# The monitor samples about every 5 seconds. After a longer silence it was not running.
LONGEST_SAMPLE_GAP = timedelta(seconds=30)


def cut_to_window(
    samples: list[MonitorSample], window: JobWindow
) -> list[MonitorSample]:
    return [
        sample
        for sample in samples
        if window.started_at <= sample.at <= window.ended_at
    ]


def report_machines(
    samples: list[MonitorSample], window: JobWindow
) -> MachineReport | None:
    """None if nothing was measured during the window."""
    if not samples:
        return None
    moments = _mark_gaps(samples)
    names = dict.fromkeys(
        machine.name for sample in samples for machine in sample.machines or []
    )
    running = [
        sample.pods_running for sample in samples if sample.pods_running is not None
    ]
    pending = [
        sample.pods_pending for sample in samples if sample.pods_pending is not None
    ]
    has_host = any(sample.engine_host for sample in samples)
    return MachineReport(
        seconds=[
            round((sample.at - window.started_at).total_seconds(), 1)
            for sample in moments
        ],
        machines=[
            _describe_computer(
                name, [_find_machine(sample, name) for sample in moments]
            )
            for name in sorted(names)
        ],
        engine_host=_describe_computer(
            "engine", [sample.engine_host for sample in moments]
        )
        if has_host
        else None,
        most_pods_running=int(max(running)) if running else None,
        most_pods_pending=int(max(pending)) if pending else None,
    )


def _mark_gaps(samples: list[MonitorSample]) -> list[MonitorSample]:
    """Adds an empty sample in each long gap, so that no line is drawn across it."""
    marked = samples[:1]
    for previous, sample in pairwise(samples):
        if sample.at - previous.at > LONGEST_SAMPLE_GAP:
            middle = previous.at + (sample.at - previous.at) / 2
            marked.append(MonitorSample(middle, None, None, None, None))
        marked.append(sample)
    return marked


def _find_machine(sample: MonitorSample, name: str) -> ComputerReading | None:
    return next(
        (machine for machine in sample.machines or [] if machine.name == name), None
    )


def _describe_computer(
    name: str, readings: list[ComputerReading | None]
) -> ComputerUsage:
    known = [reading for reading in readings if reading]
    measures = []
    for measure in MachineMeasure:
        values = [reading.values[measure] if reading else None for reading in readings]
        if any(value is not None for value in values):
            measures.append(
                MeasureOverTime(
                    measure=measure,
                    values=[
                        None if value is None else round(value, 3) for value in values
                    ],
                    size=known[-1].sizes.get(measure),
                )
            )
    return ComputerUsage(name=name, type=known[-1].type, measures=measures)
