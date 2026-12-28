"""The rollout engine's queue, reached only through the engine's own command line."""

import json
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol

from dashboard.engine_models import AttemptStatus
from dashboard.json_values import time_or_none

SECONDS_BETWEEN_READINGS = 2.0
COMMAND_TIMEOUT_SECONDS = 30


class EngineError(Exception):
    """The engine did not answer. The text can be shown to the reader."""


@dataclass(frozen=True)
class QueueRow:
    """What the dashboard may know about an attempt.

    The engine also returns who claimed it. That is left out here, at the door, so no
    page can show it by accident.
    """

    attempt_id: str
    job_id: str
    task_folder: Path
    agent: dict[str, Any]
    repeat_index: int
    retry_of: str | None
    status: AttemptStatus
    is_cancel_requested: bool
    created_at: datetime | None
    started_at: datetime | None
    finished_at: datetime | None
    result: dict[str, Any] | None  # null until it has finished


class EngineQueue(Protocol):
    def read_rows(self) -> list[QueueRow]:
        """Every attempt, oldest first; at most a few seconds old."""
        ...


class CommandLineQueue:
    """One status command serves every request that arrives within two seconds."""

    def __init__(self, root: Path, repository: Path) -> None:
        self.root = root.resolve()
        self.repository = repository
        self._lock = threading.Lock()
        self._read_at = float("-inf")
        self._latest: list[QueueRow] | EngineError = []

    def read_rows(self) -> list[QueueRow]:
        with self._lock:
            if time.monotonic() - self._read_at >= SECONDS_BETWEEN_READINGS:
                try:
                    self._latest = [parse_row(row) for row in self._run("status")]
                except EngineError as error:
                    # Kept like an answer, so a broken engine is not asked more often.
                    self._latest = error
                self._read_at = time.monotonic()
            if isinstance(self._latest, EngineError):
                raise EngineError(str(self._latest))
            return self._latest

    def _run(self, *arguments: str) -> Any:
        command = [sys.executable, "-m", "rollout_engine", "--root", str(self.root)]
        try:
            finished = subprocess.run(
                [*command, *arguments],
                check=False,
                cwd=self.repository,
                capture_output=True,
                text=True,
                timeout=COMMAND_TIMEOUT_SECONDS,
            )
        except subprocess.TimeoutExpired:
            raise EngineError("The engine took too long to answer") from None
        if finished.returncode != 0:
            raise EngineError(_last_line(finished.stderr) or "The engine failed")
        return json.loads(finished.stdout)


def parse_row(row: dict[str, Any]) -> QueueRow:
    return QueueRow(
        attempt_id=row["id"],
        job_id=row["job_id"],
        task_folder=Path(row["task"]),
        agent=row["agent"],
        repeat_index=row["repeat_index"],
        retry_of=row["predecessor"],
        status=AttemptStatus(row["status"]),
        is_cancel_requested=bool(row["cancel_requested"]),
        created_at=time_or_none(row["created_at"]),
        started_at=time_or_none(row["claimed_at"]),
        finished_at=time_or_none(row["finished_at"]),
        result=row["result"],
    )


def _last_line(error_output: str) -> str:
    """The reason at the end of a Python traceback, without the exception's name."""
    lines = error_output.strip().splitlines()
    return lines[-1].removeprefix("ValueError: ") if lines else ""
