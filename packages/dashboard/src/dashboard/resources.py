"""Reads the CPU and memory samples that evals/run_recorder.py writes."""

from dataclasses import dataclass
from datetime import datetime
from itertools import pairwise
from pathlib import Path
from typing import Any

from dashboard.files import read_json_lines
from dashboard.json_values import nested_value, number_or_none, time_or_none
from dashboard.models import (
    ContainerUsage,
    ResourceSample,
    ResourceUsage,
    Step,
    StepUsage,
)
from dashboard.network_use import measure_network


@dataclass
class _Reading:
    at: datetime
    cpu_seconds: dict[str, float]  # by container, since that container started
    memory_bytes: dict[str, float]


def read_resource_usage(path: Path, steps: list[Step]) -> ResourceUsage | None:
    lines = read_json_lines(path)
    readings = [
        reading for line in lines if (reading := _parse_reading(line)) is not None
    ]
    if not readings:
        return None
    containers = _summarize_containers(readings)
    samples = _build_samples(readings)
    return ResourceUsage(
        peak_memory_bytes=max(sample.memory_bytes for sample in samples),
        cpu_seconds=sum(container.cpu_seconds for container in containers),
        containers=containers,
        samples=samples,
        network=measure_network(lines),
        steps=_measure_steps(steps, readings[0].at, samples),
    )


def _parse_reading(line: dict[str, Any]) -> _Reading | None:
    at = time_or_none(line.get("at"))
    containers = line.get("containers")
    if at is None or not isinstance(containers, dict):
        return None
    cpu_seconds, memory_bytes = {}, {}
    for name, usage in containers.items():
        cpu = number_or_none(nested_value(usage, "cpu_seconds"))
        memory = number_or_none(nested_value(usage, "memory_bytes"))
        if cpu is not None and memory is not None:
            cpu_seconds[name], memory_bytes[name] = cpu, memory
    return _Reading(at, cpu_seconds, memory_bytes) if cpu_seconds else None


def _summarize_containers(readings: list[_Reading]) -> list[ContainerUsage]:
    """Each container, the one that used most memory first."""
    names = {name for reading in readings for name in reading.cpu_seconds}
    containers = [
        ContainerUsage(
            name=name,
            cpu_seconds=max(reading.cpu_seconds.get(name, 0) for reading in readings),
            peak_memory_bytes=round(
                max(reading.memory_bytes.get(name, 0) for reading in readings)
            ),
        )
        for name in names
    ]
    return sorted(containers, key=lambda usage: (-usage.peak_memory_bytes, usage.name))


def _build_samples(readings: list[_Reading]) -> list[ResourceSample]:
    first = readings[0]
    samples = [_build_sample(first, first, cpu_cores=0)]
    for previous, reading in pairwise(readings):
        elapsed = (reading.at - previous.at).total_seconds()
        # A container seen for the first time did all its work since the last sample.
        used = sum(
            max(0, total - previous.cpu_seconds.get(name, 0))
            for name, total in reading.cpu_seconds.items()
        )
        cores = used / elapsed if elapsed > 0 else 0
        samples.append(_build_sample(first, reading, cpu_cores=cores))
    return samples


def _build_sample(
    first: _Reading, reading: _Reading, *, cpu_cores: float
) -> ResourceSample:
    return ResourceSample(
        seconds=(reading.at - first.at).total_seconds(),
        cpu_cores=cpu_cores,
        memory_bytes=round(sum(reading.memory_bytes.values())),
    )


def _measure_steps(
    steps: list[Step], first_sample_at: datetime, samples: list[ResourceSample]
) -> list[StepUsage]:
    usages = []
    for step in steps:
        if step.started_at is None or step.duration_seconds is None:
            continue
        start = (step.started_at - first_sample_at).total_seconds()
        end = start + step.duration_seconds
        usages.append(
            StepUsage(
                step=step.number,
                start_seconds=start,
                end_seconds=end,
                cpu_seconds=_cpu_between(start, end, samples),
                peak_memory_bytes=_peak_memory_between(start, end, samples),
            )
        )
    return usages


def _cpu_between(start: float, end: float, samples: list[ResourceSample]) -> float:
    """A sample's cores were busy since the sample before, so share them out by time."""
    return sum(
        sample.cpu_cores
        * max(0, min(end, sample.seconds) - max(start, previous.seconds))
        for previous, sample in pairwise(samples)
    )


def _peak_memory_between(
    start: float, end: float, samples: list[ResourceSample]
) -> int:
    """The highest sample in the step or, in a short step, the one nearest to it."""
    during = [sample for sample in samples if start <= sample.seconds <= end]
    if during:
        return max(sample.memory_bytes for sample in during)
    middle = (start + end) / 2
    return min(samples, key=lambda sample: abs(sample.seconds - middle)).memory_bytes
