"""Finds the rollout engine's attempts, in its queue and in its folders."""

from datetime import UTC, datetime
from pathlib import Path

from dashboard.attempt_reader import (
    read_attempt_detail,
    read_attempt_performance,
    read_attempt_summary,
)
from dashboard.engine_job import measure_job
from dashboard.engine_job_models import EngineJobReport
from dashboard.engine_models import (
    AttemptDetail,
    AttemptPerformance,
    QueueOverview,
)
from dashboard.engine_queue import EngineQueue, QueueRow
from dashboard.errors import NotFoundError
from dashboard.evidence import read_evidence
from dashboard.files import find_file_inside
from dashboard.models import StepPage
from dashboard.monitor_files import read_monitor_files
from dashboard.screen_changes import add_screen_changes
from dashboard.timeline_cache import TimelineCache


class AttemptStore:
    def __init__(self, root: Path, queue: EngineQueue) -> None:
        self.root = root.resolve()
        self.queue = queue
        self._timelines = TimelineCache()

    def read_queue(self) -> QueueOverview:
        rows = self.queue.read_rows()
        return QueueOverview(
            root=str(self.root),
            attempts=[
                read_attempt_summary(row, self._folder_of(row))
                for row in reversed(rows)
            ],
        )

    def read_job(self, job_id: str) -> EngineJobReport:
        all_rows = self.queue.read_rows()
        rows = [row for row in all_rows if row.job_id == job_id]
        if not rows:
            raise NotFoundError("No such job")
        return measure_job(
            rows,
            attempts=[
                read_attempt_summary(row, self._folder_of(row))
                for row in reversed(rows)
            ],
            timelines=[self._timelines.read(row, self._folder_of(row)) for row in rows],
            monitor=read_monitor_files(self.root),
            other_rows=[row for row in all_rows if row.job_id != job_id],
            now=datetime.now(UTC),
        )

    def read_attempt(self, attempt_id: str) -> AttemptDetail:
        row = self._find_row(attempt_id)
        return read_attempt_detail(row, self._folder_of(row))

    def read_performance(self, attempt_id: str) -> AttemptPerformance:
        row = self._find_row(attempt_id)
        return read_attempt_performance(row, self._folder_of(row))

    def read_steps(self, attempt_id: str, offset: int, limit: int) -> StepPage:
        folder = self._folder_of(self._find_row(attempt_id))
        trajectory = read_evidence(folder, []).trajectory
        return StepPage(
            offset=offset,
            total_steps=len(trajectory.steps),
            has_unreadable_lines=trajectory.has_unreadable_lines,
            steps=add_screen_changes(
                trajectory.steps[offset : offset + limit],
                lambda file: find_file_inside(folder, file.path),
            ),
        )

    def find_file(self, attempt_id: str, relative_path: str) -> Path:
        folder = self._folder_of(self._find_row(attempt_id))
        found_file = find_file_inside(folder, relative_path)
        if found_file is None:
            raise NotFoundError("No such file in this attempt")
        return found_file

    def _find_row(self, attempt_id: str) -> QueueRow:
        for row in self.queue.read_rows():
            if row.attempt_id == attempt_id:
                return row
        raise NotFoundError("No such attempt")

    def _folder_of(self, row: QueueRow) -> Path:
        return self.root / "artifacts" / row.attempt_id
