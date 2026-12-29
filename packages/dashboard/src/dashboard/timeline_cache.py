"""Reads the timelines of attempts, and those of finished attempts only once."""

from pathlib import Path

from dashboard.attempt_timeline import read_timeline
from dashboard.engine_models import AttemptTimeline
from dashboard.engine_queue import QueueRow
from dashboard.evidence import read_evidence


class TimelineCache:
    def __init__(self) -> None:
        self._finished: dict[str, tuple[QueueRow, AttemptTimeline]] = {}

    def read(self, row: QueueRow, folder: Path) -> AttemptTimeline:
        known_row, timeline = self._finished.get(row.attempt_id, (None, None))
        if timeline and known_row == row:  # recovery can change a finished attempt
            return timeline
        timeline = read_timeline(
            row, folder, read_evidence(folder, []).trajectory.steps
        )
        if row.finished_at:
            self._finished[row.attempt_id] = (row, timeline)
        return timeline
