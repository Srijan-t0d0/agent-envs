"""Finds when a job ran, and counts its worlds at each moment."""

from collections import defaultdict
from datetime import datetime

from dashboard.engine_job_models import JobWindow, WorldCount
from dashboard.engine_models import AttemptStatus
from dashboard.engine_queue import QueueRow


def find_job_window(rows: list[QueueRow], now: datetime) -> JobWindow | None:
    """If only queued attempts are left, nothing runs, so it ends at the last end."""
    starts = [row.started_at for row in rows if row.started_at]
    if not starts:
        return None
    is_running = any(row.status is AttemptStatus.RUNNING for row in rows)
    ends = [row.finished_at for row in rows if row.started_at and row.finished_at]
    started_at = min(starts)
    ended_at = now if is_running else max(ends, default=started_at)
    return JobWindow(
        started_at=started_at,
        ended_at=ended_at,
        seconds=(ended_at - started_at).total_seconds(),
        is_running=is_running,
    )


def has_overlap(window: JobWindow, other_rows: list[QueueRow], now: datetime) -> bool:
    """Whether an attempt of another job ran during the window."""
    return any(
        row.started_at < window.ended_at
        and (row.finished_at or now) > window.started_at
        for row in other_rows
        if row.started_at
    )


def count_worlds(rows: list[QueueRow], window: JobWindow) -> list[WorldCount]:
    """One entry for each moment at which a count changed, and one for the end."""
    running_changes: dict[datetime, int] = defaultdict(int)
    waiting_changes: dict[datetime, int] = defaultdict(int)
    for row in rows:
        left_queue_at = row.started_at or row.finished_at  # or was cancelled in it
        if row.created_at:
            waiting_changes[row.created_at] += 1
            if left_queue_at:
                waiting_changes[left_queue_at] -= 1
        if row.started_at:
            running_changes[row.started_at] += 1
            if row.finished_at:
                running_changes[row.finished_at] -= 1

    counts: dict[float, WorldCount] = {}
    running = waiting = 0
    for moment in sorted({*running_changes, *waiting_changes, window.ended_at}):
        if moment > window.ended_at:
            break
        running += running_changes[moment]
        waiting += waiting_changes[moment]
        seconds = max(0.0, (moment - window.started_at).total_seconds())
        counts[seconds] = WorldCount(seconds=seconds, running=running, waiting=waiting)
    return list(counts.values())
