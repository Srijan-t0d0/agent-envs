"""Places the stages of every attempt on the job's own time axis."""

from datetime import datetime

from dashboard.engine_job_models import AttemptBars, JobWindow, StageBar
from dashboard.engine_models import AttemptTimeline
from dashboard.engine_queue import QueueRow


def place_attempts(
    rows: list[QueueRow], timelines: list[AttemptTimeline], window: JobWindow
) -> list[AttemptBars]:
    """In the order in which they left the queue; those that still wait come last."""
    in_order = sorted(
        zip(rows, timelines, strict=True),
        key=lambda pair: (
            pair[0].started_at or window.ended_at,
            pair[0].created_at or window.ended_at,
        ),
    )
    return [
        AttemptBars(
            attempt_id=row.attempt_id, stages=_place_stages(row, timeline, window)
        )
        for row, timeline in in_order
    ]


def _place_stages(
    row: QueueRow, timeline: AttemptTimeline, window: JobWindow
) -> list[StageBar]:
    zero: datetime | None = row.started_at or row.created_at  # as the timeline has it
    if zero is None:
        return []
    offset_seconds = (zero - window.started_at).total_seconds()
    bars = []
    for stage in timeline.stages:
        start = offset_seconds + stage.start_seconds
        has_ended = stage.seconds is not None
        end = start + stage.seconds if stage.seconds is not None else window.seconds
        start, end = max(0, start), min(end, window.seconds)
        if end > start:
            bars.append(
                StageBar(
                    stage=stage.name,
                    start_seconds=start,
                    seconds=end - start,
                    has_ended=has_ended,
                )
            )
    return bars
