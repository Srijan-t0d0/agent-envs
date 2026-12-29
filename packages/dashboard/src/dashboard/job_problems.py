"""Collects what went wrong around a job's agents: warnings and broken attempts."""

from collections import defaultdict

from dashboard.attempt_reader import describe_problem
from dashboard.engine_job_models import AttemptProblem, JobWindow, WarningGroup
from dashboard.engine_models import AttemptStatus
from dashboard.engine_queue import QueueRow
from dashboard.monitor_files import KubernetesWarning

NOT_BROKEN = {
    AttemptStatus.QUEUED,
    AttemptStatus.RUNNING,
    AttemptStatus.SUCCEEDED,
    AttemptStatus.TASK_FAILED,
    AttemptStatus.CANCELLED,
}


def group_warnings(
    warnings: list[KubernetesWarning], attempt_ids: set[str], window: JobWindow
) -> list[WarningGroup]:
    """The most frequent reason first. One that names no attempt counts if it came
    while the job ran."""
    by_reason: dict[str, list[KubernetesWarning]] = defaultdict(list)
    for warning in warnings:
        if (
            warning.attempt_id in attempt_ids
            if warning.attempt_id
            else window.started_at <= warning.at <= window.ended_at
        ):
            by_reason[warning.reason].append(warning)
    groups = [_describe_group(reason, group) for reason, group in by_reason.items()]
    return sorted(groups, key=lambda group: -group.count)


def _describe_group(reason: str, warnings: list[KubernetesWarning]) -> WarningGroup:
    latest = max(warnings, key=lambda warning: warning.at)
    return WarningGroup(
        reason=reason,
        count=sum(warning.count for warning in warnings),
        attempts=len(
            {warning.attempt_id for warning in warnings if warning.attempt_id}
        ),
        objects=sorted({warning.object for warning in warnings}),
        latest_message=latest.message,
        latest_at=latest.at,
    )


def list_problems(rows: list[QueueRow]) -> list[AttemptProblem]:
    retries = {row.retry_of: row.attempt_id for row in rows if row.retry_of}
    return [
        AttemptProblem(
            attempt_id=row.attempt_id,
            status=row.status,
            problem=describe_problem(row.result),
            retried_as=retries.get(row.attempt_id),
        )
        for row in rows
        if row.status not in NOT_BROKEN or row.attempt_id in retries
    ]
