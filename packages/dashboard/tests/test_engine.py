"""Our own rules for the engine's queue: what is shown, and who may change it."""

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from dashboard.app import create_app
from dashboard.attempt_store import AttemptStore
from dashboard.engine_models import JobRequest, UnpaidAgent
from dashboard.engine_queue import CommandLineQueue, EngineError, QueueRow, parse_row
from dashboard.errors import InvalidJobError
from dashboard.job_planner import JobPlanner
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
        self.changes: list[tuple[str, str]] = []
        self.jobs: list[dict[str, Any]] = []

    def read_rows(self) -> list[QueueRow]:
        return [parse_row(row) for row in self.status_rows]

    def submit(self, job: dict[str, Any]) -> str:
        self.jobs.append(job)
        return "b" * 32

    def cancel(self, attempt_id: str) -> None:
        self.changes.append(("cancel", attempt_id))

    def retry(self, attempt_id: str) -> str:
        self.changes.append(("retry", attempt_id))
        return "a" * 32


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


OWN_PAGE = {"Origin": ADDRESS}


@pytest.mark.parametrize("action", ["cancel", "retry"])
def test_only_our_own_page_can_change_an_attempt(tmp_path: Path, action: str) -> None:
    queue = FakeQueue(make_status_row())
    client = connect(tmp_path, queue)
    url = f"/api/engine/{action}"
    body = {"attempt_id": ATTEMPT_ID}

    for origin in ("http://evil.example", "http://127.0.0.1:3000", "null"):
        refused = client.post(url, json=body, headers={"Origin": origin})
        assert refused.status_code == 403
    assert client.post(url, json=body).status_code == 403  # no Origin at all
    # A site that points its own name at this machine agrees with itself.
    rebound = {"Origin": "http://evil.example", "Host": "evil.example"}
    assert client.post(url, json=body, headers=rebound).status_code == 400
    as_form = {**OWN_PAGE, "Content-Type": "text/plain"}
    refused = client.post(url, content=json.dumps(body), headers=as_form)
    assert refused.status_code == 415
    for method in ("GET", "PUT", "DELETE"):
        assert client.request(method, url, headers=OWN_PAGE).status_code in (404, 405)
    for bad_id in ("--help", "../x", ATTEMPT_ID.upper(), ATTEMPT_ID + "\n", ""):
        bad_body = {"attempt_id": bad_id}
        refused = client.post(url, json=bad_body, headers=OWN_PAGE)
        assert refused.status_code == 422
    assert queue.changes == []

    assert client.post(url, json=body, headers=OWN_PAGE).status_code == 200
    assert queue.changes == [(action, ATTEMPT_ID)]


def test_a_job_uses_only_unpaid_agents_and_files_in_the_repository(
    tmp_path: Path,
) -> None:
    queue = FakeQueue()
    client = connect(tmp_path, queue)
    task = "tasks/refund-over-limit"
    script = "evals/bad/refund-over-limit/wrong_ticket.py"
    job = {"tasks": [task], "agent": "python", "scripts": {task: script}, "repeats": 2}
    outside = tmp_path / "script.py"
    outside.write_text("")
    refused_changes: list[dict[str, Any]] = [
        {"tasks": ["tasks/../../outside"]},
        {"tasks": [str(tmp_path)]},
        {"tasks": ["evals"]},  # inside, but not a task
        {"tasks": []},
        {"scripts": {task: str(outside)}},
        {"scripts": {task: "../" * 20 + str(outside)}},
        {"scripts": {task: "evals/good/chatter/post-mcp.json"}},
        {"scripts": {task: "packages/dashboard/src/dashboard/app.py"}},
        {"scripts": {}},
        {"repeats": 0},
        {"repeats": 101},
        {"agent": "browser_code"},
        {"model": "some/model"},
        {"cost_approved": True},
    ]
    for change in refused_changes:
        refused = client.post("/api/engine/jobs", json=job | change, headers=OWN_PAGE)
        assert refused.status_code == 422, change
    assert client.post("/api/engine/jobs", json=job).status_code == 403
    assert queue.jobs == []

    assert client.post("/api/engine/jobs", json=job, headers=OWN_PAGE).is_success
    agent = {"kind": "python", "script": {"refund-over-limit": script}}
    assert queue.jobs == [{"tasks": [task], "agents": [agent], "repeats": 2}]


def test_a_link_cannot_lead_out_of_the_repository(tmp_path: Path) -> None:
    repository = tmp_path / "repository"
    outside = tmp_path / "outside"
    for folder in (repository / "tasks", outside):
        folder.mkdir(parents=True)
    (outside / "task.toml").write_text("")
    (repository / "tasks" / "linked").symlink_to(outside)
    request = JobRequest(tasks=["tasks/linked"], agent=UnpaidAgent.NOTHING, repeats=1)
    with pytest.raises(InvalidJobError):
        JobPlanner(repository).plan(request)
