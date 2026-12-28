import multiprocessing
import re
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from typing import Any

import pytest

from rollout_engine.queue import Queue

TASKS = Path(__file__).resolve().parents[3] / "tasks"
REFUND = str(TASKS / "refund-over-limit")
POST = str(TASKS / "chatter-post")


def config() -> dict[str, Any]:
    return {"tasks": [REFUND], "agents": [{"kind": "solution"}]}


def result(outcome: str = "completed", grade: bool | None = True) -> dict[str, Any]:
    return {
        "primary": {"outcome": outcome},
        "grade": grade,
        "usage": None,
        "cost": None,
        "writes_stopped": True,
        "cleanup": {"status": "complete"},
    }


def claim_process(root: str, barrier: Any, output: Any) -> None:
    queue = Queue(root)
    barrier.wait(timeout=10)
    output.put(queue.claim("worker"))


def test_multiprocess_claim_committed_and_unlocked(tmp_path: Path) -> None:
    queue = Queue(tmp_path)
    queue.submit(config())
    ctx = multiprocessing.get_context("spawn")
    barrier = ctx.Barrier(2)
    output = ctx.Queue()
    processes = [
        ctx.Process(target=claim_process, args=(str(tmp_path), barrier, output))
        for _ in range(2)
    ]
    for process in processes:
        process.start()
    claims = [output.get(timeout=15) for _ in processes]
    for process in processes:
        process.join(timeout=15)
        assert process.exitcode == 0
    claimed = [row for row in claims if row is not None]
    assert len(claimed) == 1
    with sqlite3.connect(queue.path, isolation_level=None) as db:
        assert db.execute("SELECT status, token FROM attempts").fetchone() == (
            "running",
            claimed[0]["token"],
        )
        db.execute("BEGIN IMMEDIATE")
        db.rollback()


def test_expansion_retry_and_stale_token(tmp_path: Path) -> None:
    queue = Queue(tmp_path)
    cfg: dict[str, Any] = config() | {"tasks": [REFUND, POST], "repeats": 2}
    job = queue.submit(cfg)
    cfg["tasks"].clear()
    rows = queue.rows(job)
    assert len(rows) == 4
    assert {(row["task"], row["repeat_index"]) for row in rows} == {
        (task, index) for task in (REFUND, POST) for index in range(2)
    }
    assert all(
        re.fullmatch(r"[0-9a-f]{32}", row["id"])
        and row["artifact_relative"] == row["id"]
        for row in rows
    )
    assert rows[0]["config"]["tasks"] == [REFUND, POST]
    assert rows[0]["agent"]["kind"] == "solution"
    ctx = multiprocessing.get_context("spawn")
    barrier = ctx.Barrier(4)
    output = ctx.Queue()
    processes = [
        ctx.Process(target=claim_process, args=(str(tmp_path), barrier, output))
        for _ in range(4)
    ]
    for process in processes:
        process.start()
    claims = [output.get(timeout=15) for _ in processes]
    for process in processes:
        process.join(timeout=15)
        assert process.exitcode == 0
    assert all(claims)
    assert len({row["id"] for row in claims if row}) == 4
    assert queue.claim("worker") is None
    first = claims[0]
    assert first is not None
    assert not queue.finish(first["id"], "stale", result())
    assert queue.finish(first["id"], first["token"], result())
    assert not queue.finish(first["id"], first["token"], result(grade=False))
    new_id = queue.retry(first["id"])
    retry = next(row for row in queue.rows(job) if row["id"] == new_id)
    assert retry["predecessor"] == first["id"] and retry["artifact_relative"] == new_id
    assert retry["task"] == first["task"] and retry["agent"] == first["agent"]
    assert retry["status"] == "queued"
    with pytest.raises(ValueError):
        queue.retry(new_id)


@pytest.mark.parametrize("cancel_first", [True, False])
def test_cancel_precedence(tmp_path: Path, cancel_first: bool) -> None:
    queue = Queue(tmp_path)
    job = queue.submit(config())
    ident = queue.rows(job)[0]["id"]
    assert queue.request_cancel(ident)
    assert queue.claim("worker") is None
    assert not queue.request_cancel(ident)
    assert queue.rows(job)[0]["status"] == "cancelled"
    queue.submit(config())
    row = queue.claim("worker")
    assert row is not None
    committed = Event()

    def first_action() -> bool:
        try:
            return (
                queue.request_cancel(row["id"])
                if cancel_first
                else queue.finish(row["id"], row["token"], result())
            )
        finally:
            committed.set()

    def second_action() -> bool:
        assert committed.wait(timeout=10)
        return (
            queue.finish(row["id"], row["token"], result())
            if cancel_first
            else queue.request_cancel(row["id"])
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        first_future = executor.submit(first_action)
        second_future = executor.submit(second_action)
        assert first_future.result(timeout=10)
        assert second_future.result(timeout=10) is cancel_first
    saved = next(item for item in queue.rows() if item["id"] == row["id"])
    assert saved["status"] == ("cancelled" if cancel_first else "succeeded")
    assert saved["result"]["usage"] is None


@pytest.mark.parametrize(
    ("outcome", "grade", "status"),
    [
        ("completed", True, "succeeded"),
        ("completed", False, "task_failed"),
        ("completed", None, "verification_error"),
        ("agent_error", None, "agent_error"),
        ("execution_error", None, "execution_error"),
        ("setup_error", None, "setup_error"),
    ],
)
def test_outcomes(
    tmp_path: Path, outcome: str, grade: bool | None, status: str
) -> None:
    queue = Queue(tmp_path)
    job = queue.submit(config())
    row = queue.claim("worker")
    assert row is not None
    assert queue.finish(row["id"], row["token"], result(outcome, grade))
    assert queue.rows(job)[0]["status"] == status
    assert queue.rows(job)[0]["result"]["grade"] is grade


@pytest.mark.parametrize("case", ["cancel", "interrupt", "cleanup"])
def test_uncertain_cancel_and_interrupt(tmp_path: Path, case: str) -> None:
    queue = Queue(tmp_path)
    job = queue.submit(config())
    row = queue.claim("worker")
    assert row is not None and queue.running()[0]["id"] == row["id"]
    receipt = result()
    if case == "cancel":
        assert queue.request_cancel(row["id"])
        receipt["writes_stopped"] = False
        assert queue.finish(row["id"], row["token"], receipt)
    else:
        if case == "cleanup":
            receipt["cleanup"]["status"] = "failed"
        assert queue.interrupt(row["id"], row["token"], receipt)
    assert queue.rows(job)[0]["status"] == (
        "interrupted" if case == "interrupt" else "needs_attention"
    )
    assert not queue.finish(row["id"], row["token"], result())


def test_attention_barrier_and_reconciliation(tmp_path: Path) -> None:
    queue = Queue(tmp_path)
    job = queue.submit(config())
    row = queue.claim("worker")
    assert row is not None
    prior = result() | {"cleanup": {"status": "failed", "residual": ["unknown"]}}
    assert queue.interrupt(row["id"], row["token"], prior)
    waiting_job = queue.submit(config())
    with pytest.raises(ValueError):
        queue.retry(row["id"])
    assert Queue(tmp_path).claim("other") is None
    ctx = multiprocessing.get_context("spawn")
    barrier = ctx.Barrier(2)
    output = ctx.Queue()
    processes = [
        ctx.Process(target=claim_process, args=(str(tmp_path), barrier, output))
        for _ in range(2)
    ]
    for process in processes:
        process.start()
    assert [output.get(timeout=15) for _ in processes] == [None, None]
    for process in processes:
        process.join(timeout=15)
        assert process.exitcode == 0
    assert not queue.reconcile(row["id"], "stale", result())
    assert not queue.reconcile(
        row["id"], row["token"], result() | {"writes_stopped": False}
    )
    assert not queue.reconcile(
        row["id"], row["token"], result() | {"cleanup": {"status": "unknown"}}
    )
    assert queue.claim("other") is None
    recovery = result() | {"previous_result": "caller cannot replace evidence"}
    assert queue.reconcile(row["id"], row["token"], recovery)
    saved = queue.rows(job)[0]
    assert saved["status"] == "interrupted"
    assert saved["result"]["previous_result"] == prior
    assert saved["artifact_relative"] == row["artifact_relative"]
    assert not queue.reconcile(row["id"], row["token"], result())
    assert queue.retry(row["id"])
    claim = queue.claim("other")
    assert claim is not None and claim["job_id"] == waiting_job


@pytest.mark.parametrize("grade", [True, False, None])
def test_evidence_errors_override_grade_without_changing_it(
    tmp_path: Path,
    grade: bool | None,
) -> None:
    queue = Queue(tmp_path)
    job = queue.submit(config())
    row = queue.claim("worker")
    assert row is not None
    receipt = result(grade=grade) | {"evidence_errors": ["write failed"]}
    assert queue.finish(row["id"], row["token"], receipt)
    saved = queue.rows(job)[0]
    assert saved["status"] == "verification_error"
    assert saved["result"] == receipt


@pytest.mark.parametrize(
    "change",
    [
        {"api_key": "secret"},
        {"tasks": []},
        {"repeats": True},
        {"repeats": 101},
        {"agents": [{"kind": "other"}]},
        {"agents": [{"kind": "solution", "api_key": "secret"}]},
        {"agents": [{"kind": "tools"}]},
        {"agents": [{"kind": "tools", "script": {"chatter-post": "x.json"}}]},
        {"agents": [{"kind": "tools", "model": "paid/model"}]},
        {"agents": [{"kind": "browser_code", "script": "x.json", "image": "a:latest"}]},
    ],
)
def test_a_wrong_job_is_refused_before_anything_runs(
    tmp_path: Path, change: dict[str, Any]
) -> None:
    queue = Queue(tmp_path)
    with pytest.raises(ValueError):
        queue.submit(config() | change)
    assert queue.rows() == []
