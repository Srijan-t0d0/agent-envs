"""Reads what a job's page needs of each attempt, and a finished attempt only once."""

from dataclasses import dataclass
from pathlib import Path

from dashboard.attempt_timeline import read_timeline
from dashboard.engine_models import AttemptTimeline
from dashboard.engine_queue import QueueRow
from dashboard.evidence import read_evidence
from dashboard.models import NetworkUse
from dashboard.network_use import read_network_use


@dataclass(frozen=True)
class AttemptRecord:
    row: QueueRow
    timeline: AttemptTimeline
    network: NetworkUse | None


class AttemptRecords:
    def __init__(self) -> None:
        self._finished: dict[str, AttemptRecord] = {}

    def read(self, row: QueueRow, folder: Path) -> AttemptRecord:
        known = self._finished.get(row.attempt_id)
        if known and known.row == row:  # recovery can change a finished attempt
            return known
        turns = read_evidence(folder, []).trajectory.steps
        record = AttemptRecord(
            row=row,
            timeline=read_timeline(row, folder, turns),
            network=read_network_use(folder / "resources.jsonl"),
        )
        if row.finished_at:
            self._finished[row.attempt_id] = record
        return record
