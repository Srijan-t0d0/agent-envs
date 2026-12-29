"""Adds up how long the pods of a job took to start, and where they ran."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from statistics import mean

from dashboard.engine_job_models import (
    MachinePods,
    PodPhase,
    PodPhaseSummary,
    PodPhaseTime,
    PodReport,
    ServicePods,
    SlowPod,
)
from dashboard.engine_models import PodStart
from dashboard.typical_time import describe_typical_time

SLOWEST_SHOWN = 8


@dataclass(frozen=True)
class JobPod:
    attempt_id: str
    start: PodStart
    phases: dict[PodPhase, float | None]


def summarize_pods(pods_by_attempt: dict[str, list[PodStart]]) -> PodReport | None:
    """None if no attempt saved its pods, as on local Docker."""
    pods = [
        JobPod(attempt_id, start, split_into_phases(start))
        for attempt_id, starts in pods_by_attempt.items()
        for start in starts
    ]
    if not pods:
        return None
    pods_by_service: dict[str, list[JobPod]] = defaultdict(list)
    for pod in pods:
        pods_by_service[pod.start.pod].append(pod)
    machine_counts = Counter(pod.start.machine for pod in pods)
    return PodReport(
        services=[
            _summarize_service(service, pods_by_service[service])
            for service in sorted(pods_by_service)
        ],
        slowest=_find_slowest(pods),
        machines=[
            MachinePods(machine=machine, pods=count)
            for machine, count in machine_counts.most_common()
        ],
    )


def split_into_phases(pod: PodStart) -> dict[PodPhase, float | None]:
    """A phase is unknown if a time that it needs is. Kubernetes gives whole seconds
    but the exact time of a pull, so a rest can be slightly below zero."""
    found, pull = pod.machine_found_seconds, pod.pull_seconds
    started, ready = pod.container_started_seconds, pod.ready_seconds
    return {
        PodPhase.FIND_MACHINE: found,
        PodPhase.PULL_IMAGE: pull,
        PodPhase.START_CONTAINER: None
        if found is None or pull is None or started is None
        else max(0, started - found - pull),
        PodPhase.BECOME_READY: None
        if started is None or ready is None
        else max(0, ready - started),
    }


def _summarize_service(service: str, pods: list[JobPod]) -> ServicePods:
    until_ready = [
        pod.start.ready_seconds for pod in pods if pod.start.ready_seconds is not None
    ]
    return ServicePods(
        service=service,
        pods=len(pods),
        pods_not_ready=len(pods) - len(until_ready),
        phases=[_summarize_phase(phase, pods) for phase in PodPhase],
        until_ready=describe_typical_time(until_ready) if until_ready else None,
    )


def _summarize_phase(phase: PodPhase, pods: list[JobPod]) -> PodPhaseSummary:
    seconds = [known for pod in pods if (known := pod.phases[phase]) is not None]
    return PodPhaseSummary(
        phase=phase,
        time=describe_typical_time(seconds) if seconds else None,
        average_seconds=mean(seconds) if seconds else None,
    )


def _find_slowest(pods: list[JobPod]) -> list[SlowPod]:
    slow_pods = [
        SlowPod(
            attempt_id=pod.attempt_id,
            service=pod.start.pod,
            machine=pod.start.machine,
            phases=[
                PodPhaseTime(phase=phase, seconds=seconds)
                for phase, seconds in pod.phases.items()
            ],
            ready_seconds=pod.start.ready_seconds,
        )
        for pod in pods
        if pod.start.ready_seconds is not None
    ]
    return sorted(slow_pods, key=lambda pod: -pod.ready_seconds)[:SLOWEST_SHOWN]
