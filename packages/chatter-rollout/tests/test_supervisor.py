import asyncio
import json
import multiprocessing
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest

from chatter_rollout.queue import Queue
from chatter_rollout.recovery import recover_attempt
from chatter_rollout.scenario import grade
from chatter_rollout.supervisor import SupervisorLock, run_queue

IMAGE = "sha256:" + "a" * 64
POSTGRES_IMAGE = os.environ.get("CHATTER_ROLLOUT_POSTGRES_IMAGE")
CODE_IMAGE = os.environ.get("CHATTER_ROLLOUT_CODE_IMAGE")
FRONTEND = os.environ.get("CHATTER_ROLLOUT_FRONTEND")
integration = pytest.mark.skipif(
    not bool(POSTGRES_IMAGE) or not bool(CODE_IMAGE) or not bool(FRONTEND),
    reason="set CHATTER_ROLLOUT_POSTGRES_IMAGE, CHATTER_ROLLOUT_CODE_IMAGE and CHATTER_ROLLOUT_FRONTEND",
)


def config() -> dict[str, Any]:
    return {
        "scenario": "post-v1",
        "modes": ["visual"],
        "repeats": 1,
        "postgres_image": IMAGE,
        "frontend": "/tmp/frontend",
    }


def lock_holder(root: str, connection: Any) -> None:
    lock = SupervisorLock(Path(root))
    try:
        connection.send("locked")
        connection.recv()
    finally:
        lock.close()
        connection.close()


def test_supervisor_lock_excludes_another_process(tmp_path: Path) -> None:
    ctx = multiprocessing.get_context("spawn")
    parent, child = ctx.Pipe()
    process = ctx.Process(target=lock_holder, args=(str(tmp_path), child))
    process.start()
    child.close()
    try:
        assert parent.poll(15) and parent.recv() == "locked"
        with pytest.raises(RuntimeError, match="already has a supervisor"):
            asyncio.run(run_queue(tmp_path))
        parent.send("release")
        process.join(15)
        assert process.exitcode == 0
        assert asyncio.run(run_queue(tmp_path)) == []
    finally:
        parent.close()
        if process.is_alive():
            process.terminate()
        process.join(15)


def test_unknown_process_identity_fails_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    queue = Queue(tmp_path)
    queue.submit(config())
    row = queue.claim("lost")
    assert row is not None
    path = tmp_path / "artifacts" / row["id"]
    path.mkdir(parents=True)
    receipt = {
        "attempt_id": row["id"],
        "database": f"chatter_world_{row['id']}",
        "postgres": {
            "name": f"chatter-rollout-{row['id']}-postgres",
            "image": IMAGE,
            "id": None,
        },
        "processes": {"execution": {"pid": 0, "start_time": "unknown"}},
    }
    (path / "attempt.json").write_text(json.dumps(receipt))

    async def forbidden(*args: Any, **kwargs: Any) -> bytes:
        pytest.fail("uncertain identity must not invoke Docker")

    monkeypatch.setattr("chatter_rollout.recovery.docker_command", forbidden)
    with pytest.raises(RuntimeError, match="operator attention"):
        asyncio.run(run_queue(tmp_path))
    saved = queue.rows()[0]
    assert saved["status"] == "needs_attention"
    assert saved["result"]["cleanup"]["status"] == "failed"
    assert saved["result"]["writes_stopped"] is False
    assert json.loads((path / "recovery.json").read_text()) == saved["result"]


@pytest.mark.parametrize("mode", ["visual", "browser_code"])
def test_slots_bound_concurrent_attempts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str
) -> None:
    queue = Queue(tmp_path)
    queue.submit(config() | {"repeats": 4, "modes": [mode], "code_image": IMAGE})

    async def check() -> None:
        entered = asyncio.Queue[str]()
        release = asyncio.Event()
        active = 0
        maximum = 0

        async def attempt(*args: Any, **kwargs: Any) -> dict[str, Any]:
            nonlocal active, maximum
            assert kwargs["execution_timeout"] == (
                300 if mode == "browser_code" else 120
            )
            active += 1
            maximum = max(maximum, active)
            await entered.put(kwargs["attempt_id"])
            await release.wait()
            active -= 1
            return {
                "primary": {"outcome": "completed"},
                "grade": True,
                "writes_stopped": True,
                "cleanup": {"status": "complete"},
            }

        monkeypatch.setattr("chatter_rollout.supervisor.run_attempt", attempt)
        task = asyncio.create_task(run_queue(tmp_path, slots=2))
        try:
            first = {await asyncio.wait_for(entered.get(), 5) for _ in range(2)}
            assert len(first) == 2
            assert len(queue.running()) == 2
            release.set()
            rows = await asyncio.wait_for(task, 5)
            assert maximum == 2
            assert len(rows) == 4 and all(row["status"] == "succeeded" for row in rows)
        finally:
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

    asyncio.run(check())


def docker(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["docker", *args], capture_output=True, text=True, check=check
    )


def container_ids(*filters: str) -> set[str]:
    return set(
        docker("container", "ls", "-a", "-q", "--no-trunc", *filters).stdout.split()
    )


def live_config(
    modes: list[str], repeats: int = 1, fault: str = "none"
) -> dict[str, Any]:
    assert (
        POSTGRES_IMAGE is not None and CODE_IMAGE is not None and FRONTEND is not None
    )
    return {
        "scenario": "post-v1",
        "modes": modes,
        "repeats": repeats,
        "postgres_image": POSTGRES_IMAGE,
        "code_image": CODE_IMAGE,
        "frontend": FRONTEND,
        "fault": fault,
    }


def assert_no_owned_containers(ident: str) -> None:
    assert not container_ids("--filter", f"label=chatter.rollout={ident}")
    assert not container_ids("--filter", f"label=harness.attempt=rollout-{ident}-code")
    sandboxes = json.loads(subprocess.check_output(["sbx", "ls", "--json"]))
    assert all(item["name"] != f"rollout-{ident}-code" for item in sandboxes)


def recover_running(root: Path) -> None:
    for row in Queue(root).running():
        result = asyncio.run(recover_attempt(root, row))
        assert result["cleanup"]["status"] == "complete", result
        assert Queue(root).interrupt(row["id"], row["token"], result)


@integration
def test_four_attempts_are_independent(tmp_path: Path) -> None:
    before = container_ids()
    queue = Queue(tmp_path)
    job = queue.submit(live_config(["visual", "browser_code"], repeats=2))
    try:
        rows = asyncio.run(run_queue(tmp_path, slots=2))
        assert len(rows) == 4 and {row["status"] for row in rows} == {"succeeded"}
        receipts = [row["result"] for row in rows]
        baselines = []
        for row, receipt in zip(rows, receipts, strict=True):
            path = tmp_path / "artifacts" / row["id"]
            baseline = json.loads((path / "baseline.json").read_text())
            final = json.loads((path / "final-state.json").read_text())
            baselines.append(baseline)
            assert receipt["grade"] is True
            assert receipt["verification"]["source"] == "independent_sql"
            assert grade(baseline, final) is True
            assert receipt["agent_mode"] == row["mode"]
            assert_no_owned_containers(row["id"])
        assert all(baseline == baselines[0] for baseline in baselines)
        for field in ("database", "url"):
            assert len({receipt[field] for receipt in receipts}) == 4
        assert len({receipt["postgres"]["id"] for receipt in receipts}) == 4
        assert {(row["mode"], row["repeat_index"]) for row in rows} == {
            (mode, index) for mode in ("visual", "browser_code") for index in range(2)
        }
        assert len(queue.rows(job)) == 4
    finally:
        recover_running(tmp_path)
        assert before <= container_ids()


@integration
def test_queue_cancellation_reaches_two_owned_slots(tmp_path: Path) -> None:
    before = container_ids()
    queue = Queue(tmp_path)
    job = queue.submit(live_config(["visual", "browser_code"], repeats=2, fault="hold"))

    async def exercise() -> None:
        stop = asyncio.Event()
        supervisor = asyncio.create_task(run_queue(tmp_path, slots=2, stop=stop))
        seen: set[str] = set()
        try:
            for _ in range(2):
                async with asyncio.timeout(100):
                    while True:
                        ready = {
                            path.parent.name
                            for path in (tmp_path / "artifacts").glob(
                                "*/execution-ready"
                            )
                        } - seen
                        if len(ready) == 2:
                            break
                        if supervisor.done():
                            pytest.fail(f"Supervisor stopped early: {await supervisor}")
                        await asyncio.sleep(0.05)
                assert len(queue.running()) == 2
                for ident in ready:
                    assert queue.request_cancel(ident)
                seen.update(ready)
            rows = await asyncio.wait_for(supervisor, 60)
            assert len(seen) == 4
            assert len(rows) == 4 and all(row["status"] == "cancelled" for row in rows)
            for row in queue.rows(job):
                assert row["result"]["primary"]["outcome"] == "cancelled"
                assert row["result"]["writes_stopped"] is True
                assert row["result"]["cleanup"]["status"] == "complete"
                assert_no_owned_containers(row["id"])
        finally:
            stop.set()
            if not supervisor.done():
                await asyncio.wait_for(supervisor, 60)

    try:
        asyncio.run(exercise())
    finally:
        recover_running(tmp_path)
        assert before <= container_ids()


def wait_ready(path: Path, process: subprocess.Popen[str]) -> None:
    deadline = time.monotonic() + 100
    while not path.exists():
        if process.poll() is not None:
            pytest.fail(f"supervisor exited before {path.name}: {process.returncode}")
        if time.monotonic() >= deadline:
            pytest.fail(f"timed out waiting for {path}")
        time.sleep(0.05)


@integration
@pytest.mark.parametrize("mode", ["visual", "browser_code"])
@pytest.mark.parametrize("phase", ["setup", "execution"])
def test_restart_recovers_owned_resources(
    tmp_path: Path, mode: str, phase: str
) -> None:
    before = container_ids()
    queue = Queue(tmp_path)
    job = queue.submit(
        live_config([mode], fault="setup_hold" if phase == "setup" else "hold")
    )
    ident = queue.rows(job)[0]["id"]
    path = tmp_path / "artifacts" / ident
    process = subprocess.Popen(
        [
            sys.executable,
            "-c",
            "import asyncio,sys; from pathlib import Path; from chatter_rollout.supervisor import run_queue; asyncio.run(run_queue(Path(sys.argv[1]), slots=1))",
            str(tmp_path),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    try:
        wait_ready(path / f"{phase}-ready", process)
        with pytest.raises(RuntimeError, match="already has a supervisor"):
            asyncio.run(run_queue(tmp_path))
        receipt = json.loads((path / "attempt.json").read_text())
        assert receipt["postgres"]["id"] in container_ids()
        evidence = {
            p: p.read_bytes()
            for p in path.rglob("*")
            if p.is_file() and (p.name == "baseline.json" or "trajectory" in p.name)
        }
        if phase == "execution":
            assert path / "baseline.json" in evidence
        os.kill(process.pid, signal.SIGKILL)
        process.wait(timeout=15)
        assert queue.rows(job)[0]["status"] == "running"
        assert receipt["postgres"]["id"] in container_ids()
        rows = asyncio.run(run_queue(tmp_path, slots=1))
        assert len(rows) == 1 and rows[0]["status"] == "interrupted"
        assert rows[0]["result"]["grade"] is None
        assert rows[0]["result"]["cleanup"]["status"] == "complete"
        assert json.loads((path / "recovery.json").read_text()) == rows[0]["result"]
        # Stopping the orphan agent may append terminal evidence, never replace prior events.
        assert all(
            p.read_bytes().startswith(data)
            if "trajectory" in p.name
            else p.read_bytes() == data
            for p, data in evidence.items()
        )
        for record in receipt["processes"].values():
            with pytest.raises(ProcessLookupError):
                os.killpg(record["pid"], 0)
        assert_no_owned_containers(ident)
        assert before <= container_ids()
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=15)
        recover_running(tmp_path)
        assert before <= container_ids()
