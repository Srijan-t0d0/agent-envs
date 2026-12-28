"""Durable local queue of attempts, in one SQLite file.

Terminal statuses are succeeded, task_failed, verification_error, agent_error,
model_error, execution_error, setup_error, cancelled, interrupted and needs_attention.
Cleanup must report {"status": "complete"}; unknown cleanup is not safe.
"""

import json
import sqlite3
import uuid
from collections.abc import Generator
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Any

from rollout_engine.settings import plan_job

# The world broke, so nobody knows what the agent would have done.
BROKEN_WORLD = {"setup_error", "verification_error", "interrupted"}


def agent_has_result(result: dict[str, Any]) -> bool:
    """Whether the agent failed or was graded before the attempt was interrupted."""
    for record in (result, result.get("saved") or {}):
        outcome = (record.get("primary") or {}).get("outcome")
        if (
            outcome in {"agent_error", "execution_error"}
            or record.get("grade") is not None
        ):
            return True
    return False


class Queue:
    def __init__(self, root: Path | str) -> None:
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.path = self.root / "queue.sqlite3"
        with closing(self._connect()) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY, config_json TEXT NOT NULL, created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS attempts (
                    id TEXT PRIMARY KEY, job_id TEXT NOT NULL REFERENCES jobs(id),
                    task TEXT NOT NULL, agent_json TEXT NOT NULL, repeat_index INTEGER NOT NULL, predecessor TEXT,
                    status TEXT NOT NULL, token TEXT, owner TEXT, created_at TEXT NOT NULL,
                    claimed_at TEXT, finished_at TEXT, cancel_requested INTEGER NOT NULL DEFAULT 0,
                    artifact_relative TEXT NOT NULL, result_json TEXT
                );
            """)

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=1, isolation_level=None)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA busy_timeout=1000")
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA foreign_keys=ON")
        except BaseException:
            db.close()
            raise
        return db

    @contextmanager
    def _transaction(self) -> Generator[sqlite3.Connection]:
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                yield db
                db.commit()
            except BaseException:
                db.rollback()
                raise

    def submit(self, config: dict[str, Any], folder: Path | None = None) -> str:
        """Queue every task with every agent; paths are relative to folder."""
        planned = plan_job(config, folder or Path.cwd())
        encoded = json.dumps(config, allow_nan=False, sort_keys=True)
        job_id = uuid.uuid4().hex
        with self._transaction() as db:
            db.execute(
                "INSERT INTO jobs VALUES (?, ?, strftime('%Y-%m-%dT%H:%M:%fZ','now'))",
                (job_id, encoded),
            )
            for task, agent, index in planned:
                ident = uuid.uuid4().hex
                db.execute(
                    """INSERT INTO attempts
                    (id, job_id, task, agent_json, repeat_index, status, created_at, artifact_relative)
                    VALUES (?, ?, ?, ?, ?, 'queued', strftime('%Y-%m-%dT%H:%M:%fZ','now'), ?)""",
                    (ident, job_id, task, json.dumps(agent), index, ident),
                )
        return job_id

    def claim(self, owner: str, max_stuck: int = 0) -> dict[str, Any] | None:
        """Take the oldest queued attempt, unless too many others are stuck."""
        with self._transaction() as db:
            if self._count(db, "needs_attention") > max_stuck:
                return None
            row = db.execute(
                "SELECT id FROM attempts WHERE status='queued' AND cancel_requested=0 ORDER BY created_at, rowid LIMIT 1"
            ).fetchone()
            if row is None:
                return None
            token = uuid.uuid4().hex
            db.execute(
                """UPDATE attempts SET status='running', token=?, owner=?,
                claimed_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
                WHERE id=? AND status='queued' AND cancel_requested=0""",
                (token, owner, row["id"]),
            )
            return self._fetch(db, "a.id=?", (row["id"],))[0]

    def request_cancel(self, ident: str) -> bool:
        with self._transaction() as db:
            cursor = db.execute(
                """UPDATE attempts SET cancel_requested=1,
                status=CASE WHEN status='queued' THEN 'cancelled' ELSE status END,
                finished_at=CASE WHEN status='queued' THEN strftime('%Y-%m-%dT%H:%M:%fZ','now') ELSE finished_at END
                WHERE id=? AND status IN ('queued', 'running')""",
                (ident,),
            )
            return cursor.rowcount == 1

    def finish(self, ident: str, token: str, result: dict[str, Any]) -> bool:
        return self._finish(ident, token, result, interrupted=False)

    def interrupt(self, ident: str, token: str, result: dict[str, Any]) -> bool:
        return self._finish(ident, token, result, interrupted=True)

    def _finish(
        self, ident: str, token: str, result: dict[str, Any], *, interrupted: bool
    ) -> bool:
        with self._transaction() as db:
            row = db.execute(
                "SELECT cancel_requested FROM attempts WHERE id=? AND status='running' AND token=?",
                (ident, token),
            ).fetchone()
            if row is None:
                return False
            cleanup = result.get("cleanup")
            clean = isinstance(cleanup, dict) and cleanup.get("status") == "complete"
            if not clean or (
                row["cancel_requested"] and result.get("writes_stopped") is not True
            ):
                status = "needs_attention"
            elif row["cancel_requested"]:
                status = "cancelled"
            elif interrupted:
                status = "interrupted"
            else:
                primary = result.get("primary")
                outcome = primary.get("outcome") if isinstance(primary, dict) else None
                if outcome == "completed":
                    grade = result.get("grade")
                    status = (
                        "verification_error"
                        if result.get("evidence_errors")
                        else "succeeded"
                        if grade is True
                        else "task_failed"
                        if grade is False
                        else "verification_error"
                    )
                elif outcome in (
                    "agent_error",
                    "model_error",
                    "execution_error",
                    "setup_error",
                    "verification_error",
                ):
                    status = outcome
                else:
                    status = "needs_attention"
            encoded = json.dumps(result, allow_nan=False)
            db.execute(
                """UPDATE attempts SET status=?, result_json=?,
                finished_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id=?""",
                (status, encoded, ident),
            )
            if self._should_retry(db, ident, status, result):
                self._queue_again(db, ident)
            return True

    def _should_retry(
        self, db: sqlite3.Connection, ident: str, status: str, result: dict[str, Any]
    ) -> bool:
        if status not in BROKEN_WORLD:
            return False
        # The engine can be stopped after the agent has failed: that is no broken world.
        if status == "interrupted" and agent_has_result(result):
            return False
        row = db.execute(
            """SELECT j.config_json FROM attempts a JOIN jobs j ON j.id=a.job_id
            WHERE a.id=?""",
            (ident,),
        ).fetchone()
        retries: int = json.loads(row["config_json"]).get("retries", 0)
        return self._count_earlier(db, ident) < retries

    def _count_earlier(self, db: sqlite3.Connection, ident: str) -> int:
        """How many attempts this one replaces, directly or through others."""
        row = db.execute(
            """WITH RECURSIVE earlier(id) AS (
                SELECT predecessor FROM attempts WHERE id=?
                UNION ALL
                SELECT a.predecessor FROM attempts a JOIN earlier e ON a.id=e.id
            ) SELECT COUNT(id) FROM earlier""",
            (ident,),
        ).fetchone()
        return int(row[0])

    def _queue_again(self, db: sqlite3.Connection, ident: str) -> str:
        """Add a new attempt that replaces this one; this one stays as evidence."""
        new_id = uuid.uuid4().hex
        db.execute(
            """INSERT INTO attempts
            (id, job_id, task, agent_json, repeat_index, predecessor, status, created_at, artifact_relative)
            SELECT ?, job_id, task, agent_json, repeat_index, id, 'queued',
                strftime('%Y-%m-%dT%H:%M:%fZ','now'), ?
            FROM attempts WHERE id=?""",
            (new_id, new_id, ident),
        )
        return new_id

    def reconcile(self, ident: str, token: str, result: dict[str, Any]) -> bool:
        """Record trusted manual recovery, retaining the original result evidence."""
        cleanup = result.get("cleanup")
        if (
            result.get("writes_stopped") is not True
            or not isinstance(cleanup, dict)
            or cleanup.get("status") != "complete"
        ):
            return False
        with self._transaction() as db:
            row = db.execute(
                "SELECT result_json FROM attempts WHERE id=? AND status='needs_attention' AND token=?",
                (ident, token),
            ).fetchone()
            if row is None:
                return False
            previous = (
                json.loads(row["result_json"])
                if row["result_json"] is not None
                else None
            )
            encoded = json.dumps(
                {**result, "previous_result": previous}, allow_nan=False
            )
            db.execute(
                """UPDATE attempts SET status='interrupted', result_json=?,
                finished_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id=?""",
                (encoded, ident),
            )
            return True

    def _fetch(
        self, db: sqlite3.Connection, where: str, args: tuple[Any, ...]
    ) -> list[dict[str, Any]]:
        rows = db.execute(
            f"SELECT a.*, j.config_json FROM attempts a JOIN jobs j ON j.id=a.job_id WHERE {where} ORDER BY a.created_at, a.rowid",
            args,
        )
        result: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item["config"] = json.loads(item.pop("config_json"))
            item["agent"] = json.loads(item.pop("agent_json"))
            raw = item.pop("result_json")
            item["result"] = json.loads(raw) if raw is not None else None
            result.append(item)
        return result

    def _count(self, db: sqlite3.Connection, status: str) -> int:
        query = "SELECT COUNT(*) FROM attempts WHERE status=?"
        return int(db.execute(query, (status,)).fetchone()[0])

    def count(self, status: str) -> int:
        with closing(self._connect()) as db:
            return self._count(db, status)

    def rows(self, job_id: str | None = None) -> list[dict[str, Any]]:
        with closing(self._connect()) as db:
            return self._fetch(
                db,
                "1" if job_id is None else "a.job_id=?",
                () if job_id is None else (job_id,),
            )

    def running(self) -> list[dict[str, Any]]:
        with closing(self._connect()) as db:
            return self._fetch(db, "a.status='running'", ())

    def running_to_cancel(self) -> set[str]:
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT id FROM attempts WHERE status='running' AND cancel_requested=1"
            )
            return {row["id"] for row in rows}

    def queued_agents(self) -> list[dict[str, Any]]:
        """The settings of every agent that still has work, each one once."""
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT DISTINCT agent_json FROM attempts WHERE status='queued'"
            )
            return [json.loads(row["agent_json"]) for row in rows]

    def retry(self, ident: str) -> str:
        """Queue a finished attempt again because a person asked for it."""
        with self._transaction() as db:
            row = db.execute(
                "SELECT status FROM attempts WHERE id=?",
                (ident,),
            ).fetchone()
            if row is None or row["status"] in ("queued", "running", "needs_attention"):
                raise ValueError("Only resolved terminal attempts can be retried")
            return self._queue_again(db, ident)
