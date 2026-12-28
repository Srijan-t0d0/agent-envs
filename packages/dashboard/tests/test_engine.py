"""Our own rules for the engine's queue: what is never shown, and how often it is read."""

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from dashboard.app import create_app
from dashboard.attempt_store import AttemptStore
from dashboard.engine_queue import CommandLineQueue, EngineError, QueueRow, parse_row
from dashboard.job_store import JobStore

ATTEMPT_ID = "0123456789abcdef" * 2
ADDRESS = "http://127.0.0.1:8090"


def make_status_row(**changes: Any) -> dict[str, Any]:
    """One row as `python -m rollout_engine status` prints it, with a token added."""
    return {
        "id": ATTEMPT_ID,
        "job_id": "f" * 32,
        "task": "/tasks/refund",
        "repeat_index": 0,
        "predecessor": None,
        "status": "task_failed",
        "token": "SECRET-token",
        "owner": "SECRET-owner",
        "created_at": "2026-12-01T10:00:00Z",
        "claimed_at": "2026-12-01T10:00:01Z",
        "finished_at": "2026-12-01T10:00:09Z",
        "cancel_requested": 0,
        "artifact_relative": ATTEMPT_ID,
        "config": {"agents": [{"api_key": "SECRET-config"}]},
        "agent": {"kind": "python", "script": "/x/a.py", "api_key": "SECRET-key"},
        "result": {"reward": 0.0, "grade": False, "token": "SECRET-result"},
        **changes,
    }


class FakeQueue:
    def __init__(self, *status_rows: dict[str, Any]) -> None:
        self.status_rows = status_rows

    def read_rows(self) -> list[QueueRow]:
        return [parse_row(row) for row in self.status_rows]


def connect(root: Path, queue: FakeQueue) -> TestClient:
    app = create_app(JobStore([]), None, AttemptStore(root, queue))
    return TestClient(app, base_url=ADDRESS)


def test_tokens_owners_and_keys_are_left_out(tmp_path: Path) -> None:
    client = connect(tmp_path, FakeQueue(make_status_row()))
    attempt = f"/api/engine/attempts/{ATTEMPT_ID}"
    for path in ("/api/engine/queue", attempt, f"{attempt}/performance"):
        answer = client.get(path)
        assert answer.status_code == 200
        assert "SECRET" not in answer.text


def test_one_status_command_serves_requests_close_together(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = 100.0
    commands = []

    def fail(_: CommandLineQueue, *arguments: str) -> None:
        commands.append(arguments)
        raise EngineError("broken")

    monkeypatch.setattr("dashboard.engine_queue.time.monotonic", lambda: now)
    monkeypatch.setattr(CommandLineQueue, "_run", fail)
    queue = CommandLineQueue(tmp_path, tmp_path)
    for _ in range(3):
        with pytest.raises(EngineError):
            queue.read_rows()
    assert commands == [("status",)]  # a failure is shared too
    now += 2
    with pytest.raises(EngineError):
        queue.read_rows()
    assert len(commands) == 2


def test_a_running_attempt_shows_its_stage_before_it_has_other_files(
    tmp_path: Path,
) -> None:
    running = make_status_row(status="running", finished_at=None, result=None)
    client = connect(tmp_path, FakeQueue(running))
    url = f"/api/engine/attempts/{ATTEMPT_ID}"
    assert client.get(url).json()["stage"] is None
    folder = tmp_path / "artifacts" / ATTEMPT_ID
    folder.mkdir(parents=True)
    (folder / "attempt.json").write_text(json.dumps({"state": "execution"}))
    assert client.get(url).json()["stage"] == "agent"


def test_without_an_engine_there_is_no_queue() -> None:
    client = TestClient(create_app(JobStore([])), base_url=ADDRESS)
    assert client.get("/api/engine").json() == {"is_connected": False}
    assert client.get("/api/engine/queue").status_code == 404
