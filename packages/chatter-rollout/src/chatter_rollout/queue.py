"""Durable local queue for scripted post-v1 attempts.

Evaluations use Harbor instead; this queue is only reached from the CLI.

Terminal statuses are succeeded, task_failed, verification_error, agent_error,
execution_error, setup_error, cancelled, interrupted and needs_attention.
Cleanup must report {"status": "complete"}; unknown cleanup is not safe.
"""

import json
import re
import sqlite3
import uuid
from collections.abc import Generator
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Any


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
                    mode TEXT NOT NULL, repeat_index INTEGER NOT NULL, predecessor TEXT,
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

    def submit(self, config: dict[str, Any]) -> str:
        allowed = {
            "scenario",
            "modes",
            "repeats",
            "postgres_image",
            "code_image",
            "frontend",
            "fault",
        }
        if not isinstance(config, dict) or set(config) - allowed:
            raise ValueError("Unknown config keys")
        modes = config.get("modes")
        repeats = config.get("repeats")
        if config.get("scenario") != "post-v1":
            raise ValueError("Unsupported scenario")
        if (
            not isinstance(modes, list)
            or not modes
            or any(
                not isinstance(mode, str) or mode not in {"visual", "browser_code"}
                for mode in modes
            )
            or len(set(modes)) != len(modes)
        ):
            raise ValueError("Invalid modes")
        if type(repeats) is not int or not 1 <= repeats <= 100:
            raise ValueError("Invalid repeats")
        for key in ("postgres_image", "code_image"):
            value = config.get(key)
            required = key == "postgres_image" or "browser_code" in modes
            if (value is None and (required or key in config)) or (
                value is not None
                and (
                    not isinstance(value, str)
                    or not re.fullmatch(r"sha256:[0-9a-f]{64}", value)
                )
            ):
                raise ValueError("Invalid immutable image")
        frontend = config.get("frontend")
        if not isinstance(frontend, str) or not Path(frontend).is_absolute():
            raise ValueError("Frontend must be an absolute path")
        if config.get("fault", "none") not in (
            "none",
            "setup",
            "agent",
            "hold",
            "cleanup",
            "setup_hold",
        ):
            raise ValueError("Invalid fault")
        encoded = json.dumps(config, allow_nan=False, sort_keys=True)
        job_id = uuid.uuid4().hex
        with self._transaction() as db:
            db.execute(
                "INSERT INTO jobs VALUES (?, ?, strftime('%Y-%m-%dT%H:%M:%fZ','now'))",
                (job_id, encoded),
            )
            for mode in modes:
                for index in range(repeats):
                    ident = uuid.uuid4().hex
                    db.execute(
                        """INSERT INTO attempts
                        (id, job_id, mode, repeat_index, status, created_at, artifact_relative)
                        VALUES (?, ?, ?, ?, 'queued', strftime('%Y-%m-%dT%H:%M:%fZ','now'), ?)""",
                        (ident, job_id, mode, index, ident),
                    )
        return job_id

    def claim(self, owner: str) -> dict[str, Any] | None:
        with self._transaction() as db:
            if db.execute(
                "SELECT 1 FROM attempts WHERE status='needs_attention' LIMIT 1"
            ).fetchone():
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
            return True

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
            raw = item.pop("result_json")
            item["result"] = json.loads(raw) if raw is not None else None
            result.append(item)
        return result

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

    def retry(self, ident: str) -> str:
        with self._transaction() as db:
            row = db.execute(
                "SELECT job_id, mode, repeat_index, status FROM attempts WHERE id=?",
                (ident,),
            ).fetchone()
            if row is None or row["status"] in ("queued", "running", "needs_attention"):
                raise ValueError("Only resolved terminal attempts can be retried")
            new_id = uuid.uuid4().hex
            db.execute(
                """INSERT INTO attempts
                (id, job_id, mode, repeat_index, predecessor, status, created_at, artifact_relative)
                VALUES (?, ?, ?, ?, ?, 'queued', strftime('%Y-%m-%dT%H:%M:%fZ','now'), ?)""",
                (
                    new_id,
                    row["job_id"],
                    row["mode"],
                    row["repeat_index"],
                    ident,
                    new_id,
                ),
            )
            return new_id
