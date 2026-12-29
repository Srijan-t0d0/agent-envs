"""Who may run the queue, how much at once, and when it must stop."""

import asyncio
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest

from rollout_engine.attempt import AttemptOptions
from rollout_engine.queue import Queue
from rollout_engine.settings import ClusterSettings
from rollout_engine.supervisor import (
    MAX_RECOVERING,
    Controller,
    SupervisorLock,
    run_queue,
)

TASK = str(Path(__file__).resolve().parents[3] / "tasks" / "refund-over-limit")


def config(repeats: int = 1) -> dict[str, Any]:
    return {"tasks": [TASK], "agents": [{"kind": "nothing"}], "repeats": repeats}


def finished(cleanup: str = "complete") -> dict[str, Any]:
    return {
        "primary": {"outcome": "completed"},
        "grade": True,
        "writes_stopped": True,
        "cleanup": {"status": cleanup},
    }


def test_only_one_supervisor_per_queue(tmp_path: Path) -> None:
    lock = SupervisorLock(tmp_path)
    try:
        code = (
            "import sys; from pathlib import Path;"
            "from rollout_engine.supervisor import SupervisorLock;"
            "SupervisorLock(Path(sys.argv[1]))"
        )
        other = subprocess.run(
            [sys.executable, "-c", code, str(tmp_path)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert "already has a supervisor" in other.stderr
    finally:
        lock.close()


def test_max_running_limits_how_many_run_at_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    running = most = 0

    async def attempt(options: AttemptOptions) -> dict[str, Any]:
        nonlocal running, most
        running += 1
        most = max(most, running)
        await asyncio.sleep(0.1)
        running -= 1
        return finished()

    monkeypatch.setattr("rollout_engine.supervisor.run_attempt", attempt)
    Queue(tmp_path).submit(config(repeats=5))
    rows = asyncio.run(run_queue(tmp_path, max_running=2))
    assert most == 2
    assert {row["status"] for row in rows} == {"succeeded"}


def test_an_unclean_attempt_stops_new_work(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def attempt(options: AttemptOptions) -> dict[str, Any]:
        return finished(cleanup="failed")

    monkeypatch.setattr("rollout_engine.supervisor.run_attempt", attempt)
    Queue(tmp_path).submit(config(repeats=2))
    rows = asyncio.run(run_queue(tmp_path))
    assert [row["status"] for row in rows] == ["needs_attention", "queued"]
    with pytest.raises(RuntimeError, match="reconciliation"):
        asyncio.run(run_queue(tmp_path))


def test_stuck_attempts_take_a_place_until_there_are_too_many(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    started = running = most_after_stuck = 0

    async def attempt(options: AttemptOptions) -> dict[str, Any]:
        nonlocal started, running, most_after_stuck
        started += 1
        number = started
        if number > 2:
            running += 1
            most_after_stuck = max(most_after_stuck, running)
            await asyncio.sleep(0.02)
            running -= 1
        return finished(cleanup="failed" if number in {1, 5} else "complete")

    monkeypatch.setattr("rollout_engine.supervisor.run_attempt", attempt)
    Queue(tmp_path).submit(config(repeats=8))
    rows = asyncio.run(run_queue(tmp_path, max_running=2, max_stuck=1))
    statuses = [row["status"] for row in rows]
    assert statuses[:5] == ["needs_attention", *["succeeded"] * 3, "needs_attention"]
    assert set(statuses[5:]) == {"queued"}
    assert most_after_stuck == 1


def test_a_stopped_engine_leaves_the_retry_waiting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def stop_during_the_attempt() -> list[dict[str, Any]]:
        stop = asyncio.Event()

        async def attempt(options: AttemptOptions) -> dict[str, Any]:
            stop.set()
            await asyncio.sleep(60)
            return finished()

        monkeypatch.setattr("rollout_engine.supervisor.run_attempt", attempt)
        return await run_queue(tmp_path, stop=stop)

    Queue(tmp_path).submit(config() | {"retries": 3})
    rows = asyncio.run(stop_during_the_attempt())
    assert [row["status"] for row in rows] == ["interrupted", "queued"]
    assert rows[1]["predecessor"] == rows[0]["id"]


def test_lost_attempts_are_cleaned_up_together_up_to_a_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cleaning = most = 0

    async def recover(root: Path, row: dict[str, Any]) -> dict[str, Any]:
        nonlocal cleaning, most
        cleaning += 1
        most = max(most, cleaning)
        await asyncio.sleep(0.05)
        cleaning -= 1
        return finished()

    monkeypatch.setattr("rollout_engine.supervisor.recover_attempt", recover)
    queue = Queue(tmp_path)
    queue.submit(config(repeats=MAX_RECOVERING + 5))
    while queue.claim("killed"):
        pass
    rows = asyncio.run(run_queue(tmp_path))
    assert most == MAX_RECOVERING
    assert {row["status"] for row in rows} == {"interrupted"}


def test_a_stuck_cleanup_does_not_keep_the_others_waiting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    queue = Queue(tmp_path)
    queue.submit(config(repeats=4))
    stuck = queue.claim("killed")
    assert stuck is not None
    while len(queue.running()) < 3:
        queue.claim("killed")

    async def recover(root: Path, row: dict[str, Any]) -> dict[str, Any]:
        return finished(cleanup="failed" if row["id"] == stuck["id"] else "complete")

    monkeypatch.setattr("rollout_engine.supervisor.recover_attempt", recover)
    with pytest.raises(RuntimeError, match="operator attention"):
        asyncio.run(run_queue(tmp_path))
    assert [row["status"] for row in queue.rows()] == [
        *("needs_attention", "interrupted", "interrupted"),
        "queued",  # nothing new starts
    ]


def test_only_a_cluster_may_run_more_than_sixteen(tmp_path: Path) -> None:
    cluster = ClusterSettings(context="any", registry="any")
    assert asyncio.run(run_queue(tmp_path, 200, cluster=cluster)) == []
    with pytest.raises(ValueError, match="16"):
        asyncio.run(run_queue(tmp_path, 17))


def test_attempts_in_a_cluster_do_not_all_start_at_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    started: list[float] = []

    async def attempt(options: AttemptOptions) -> dict[str, Any]:
        started.append(time.monotonic())
        return finished()

    monkeypatch.setattr("rollout_engine.supervisor.run_attempt", attempt)
    monkeypatch.setattr("rollout_engine.supervisor.CLUSTER_STARTS_PER_SECOND", 20)
    queue = Queue(tmp_path)
    queue.submit(config(repeats=4))
    cluster = ClusterSettings(context="unused", registry="unused")
    asyncio.run(Controller(queue, 4, 0, asyncio.Event(), cluster, None).run())
    assert len(started) == 4
    assert started[-1] - started[0] >= 3 / 20
