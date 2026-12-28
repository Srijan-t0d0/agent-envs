"""The rollout engine's queue, reached only through the engine's own command line."""

import json
import subprocess
import sys
import tempfile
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


class EngineRefusal(EngineError):
    """The engine understood the request and said no."""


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

    def submit(self, job: dict[str, Any]) -> str:
        """Queue a job and return its id."""
        ...

    def cancel(self, attempt_id: str) -> None: ...

    def retry(self, attempt_id: str) -> str:
        """Queue the attempt again and return the new attempt's id."""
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

    def submit(self, job: dict[str, Any]) -> str:
        with tempfile.TemporaryDirectory() as folder:
            job_file = Path(folder) / "job.json"
            job_file.write_text(json.dumps(job))
            return str(self._change("submit", str(job_file))["job_id"])

    def cancel(self, attempt_id: str) -> None:
        if not self._change("cancel", attempt_id)["requested"]:
            raise EngineRefusal("Only a queued or running attempt can be cancelled")

    def retry(self, attempt_id: str) -> str:
        return str(self._change("retry", attempt_id)["attempt_id"])

    def _change(self, *arguments: str) -> Any:
        """Run a command that writes, and make the next reader see what it did."""
        try:
            return self._run(*arguments)
        finally:
            with self._lock:
                self._read_at = float("-inf")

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
            raise _read_failure(finished.stderr)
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


def _read_failure(error_output: str) -> EngineError:
    """The reason is the last line of a Python traceback. The engine raises a
    ValueError for a request that it refuses."""
    last_line = (error_output.strip().splitlines() or ["The engine failed"])[-1]
    refusal = last_line.removeprefix("ValueError: ")
    return EngineError(last_line) if refusal == last_line else EngineRefusal(refusal)
