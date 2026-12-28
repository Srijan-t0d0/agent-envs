"""The engine on real containers: cancelled, killed and with a crashing world.

Needs Docker and the task images, so it runs only when asked:
    ROLLOUT_ENGINE_LIVE=1 uv run pytest packages/rollout-engine/tests/test_live.py
"""

import asyncio
import json
import os
import signal
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from rollout_engine.containers import project_name
from rollout_engine.queue import Queue
from rollout_engine.supervisor import run_queue

pytestmark = pytest.mark.skipif(
    not os.environ.get("ROLLOUT_ENGINE_LIVE"), reason="needs Docker and task images"
)
TASKS = Path(__file__).resolve().parents[3] / "tasks"


def names(ident: str) -> str:
    """Every container, network, volume and image that carries this attempt's name."""
    project = project_name(ident)
    listed = [
        subprocess.run(command, capture_output=True, text=True, check=True).stdout
        for command in (
            ["docker", "ps", "-a", "--format", "{{.Names}}"],
            ["docker", "network", "ls", "--format", "{{.Name}}"],
            ["docker", "volume", "ls", "--format", "{{.Name}}"],
            ["docker", "image", "ls", "--format", "{{.Repository}}"],
        )
    ]
    return "\n".join(
        line for text in listed for line in text.splitlines() if project in line
    )


def submit(root: Path, script: str) -> str:
    """Queue one attempt whose agent runs this Python in its container."""
    (root / "agent").mkdir(parents=True)
    (root / "agent" / "agent.py").write_text(script)
    queue = Queue(root / "queue")
    job = queue.submit(
        {
            "tasks": [str(TASKS / "chatter-post")],
            "agents": [{"kind": "python", "script": str(root / "agent" / "agent.py")}],
        }
    )
    return str(queue.rows(job)[0]["id"])


def wait_for(condition: Any, seconds: float = 90) -> None:
    deadline = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.1)


@pytest.fixture
def supervisor(tmp_path: Path) -> Iterator[Any]:
    started: list[subprocess.Popen[bytes]] = []

    def start() -> subprocess.Popen[bytes]:
        command = [sys.executable, "-m", "rollout_engine", "--root"]
        process = subprocess.Popen(
            [*command, str(tmp_path / "queue"), "run"], stdout=subprocess.DEVNULL
        )
        started.append(process)
        return process

    yield start
    for process in started:
        if process.poll() is None:
            process.terminate()
            process.wait(60)


@pytest.mark.parametrize("phase", ["start", "agent"])
def test_a_killed_engine_cleans_up_when_it_starts_again(
    tmp_path: Path, supervisor: Any, phase: str
) -> None:
    ident = submit(tmp_path, "import time; time.sleep(120)")
    receipt = tmp_path / "queue" / "artifacts" / ident / "attempt.json"

    def reached() -> bool:
        if not receipt.exists():
            return False
        record = json.loads(receipt.read_text())["processes"].get(phase, {})
        return bool(record.get("start_time"))

    process = supervisor()
    wait_for(reached)
    process.send_signal(signal.SIGKILL)
    process.wait()
    left = json.loads(receipt.read_text())["processes"][phase]["pid"]
    os.killpg(left, 0)  # the program it started is still running
    if phase == "agent":
        assert names(ident)

    (row,) = asyncio.run(run_queue(tmp_path / "queue"))
    assert row["status"] == "interrupted"
    assert row["result"]["grade"] is None
    with pytest.raises(ProcessLookupError):
        os.killpg(left, 0)
    assert names(ident) == ""


def test_cancelling_stops_the_agent_and_removes_the_world(
    tmp_path: Path, supervisor: Any
) -> None:
    ident = submit(tmp_path, "import time; time.sleep(120)")
    queue = Queue(tmp_path / "queue")
    process = supervisor()
    wait_for((tmp_path / "queue/artifacts" / ident / "agent/output.txt").exists)
    assert queue.request_cancel(ident)
    process.wait(90)
    (row,) = queue.rows()
    assert row["status"] == "cancelled"
    assert names(ident) == ""


def test_a_crashed_world_is_an_error_not_a_failure(
    tmp_path: Path, supervisor: Any
) -> None:
    ident = submit(tmp_path, "import time; time.sleep(8)")
    process = supervisor()
    folder = tmp_path / "queue" / "artifacts" / ident
    wait_for((folder / "agent/output.txt").exists)
    subprocess.run(["docker", "kill", f"{project_name(ident)}-app-1"], check=True)
    process.wait(120)
    (row,) = Queue(tmp_path / "queue").rows()
    assert row["status"] == "verification_error"
    assert row["result"]["grade"] is None
    assert (folder / "containers.log").stat().st_size > 0
    assert names(ident) == ""
