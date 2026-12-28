"""The engine on real containers: cancelled, killed and with a crashing world.

Every test runs with Docker and in a cluster. Both need Docker and the task images, and
the second needs the local cluster from kind/create.sh, so they run only when asked:
    ROLLOUT_ENGINE_LIVE=docker uv run pytest packages/rollout-engine/tests/test_live.py
    ROLLOUT_ENGINE_LIVE=cluster uv run pytest packages/rollout-engine/tests/test_live.py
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

from rollout_engine.queue import Queue
from rollout_engine.settings import ClusterSettings
from rollout_engine.supervisor import run_queue
from rollout_engine.world import project_name

LIVE = os.environ.get("ROLLOUT_ENGINE_LIVE")
pytestmark = pytest.mark.skipif(
    LIVE not in {"docker", "cluster"}, reason="needs Docker and task images"
)
REPOSITORY = Path(__file__).resolve().parents[3]
TASKS = REPOSITORY / "tasks"
CLUSTER = (
    ClusterSettings(
        context="kind-rollout",
        registry="localhost:5001",
        kubeconfig=str(REPOSITORY / "runs/kind/config"),
    )
    if LIVE == "cluster"
    else None
)


def kubectl(*arguments: str) -> str:
    assert CLUSTER is not None and CLUSTER.kubeconfig is not None
    command = ["kubectl", "--kubeconfig", CLUSTER.kubeconfig]
    command += ["--context", CLUSTER.context, *arguments]
    return subprocess.run(command, capture_output=True, text=True, check=True).stdout


def names(ident: str) -> str:
    """Every container, network, volume and image that carries this attempt's name."""
    project = project_name(ident)
    if CLUSTER is not None:
        spaces = kubectl("get", "namespaces", "--output", "name").splitlines()
        return "\n".join(line for line in spaces if project in line)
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


def submit(root: Path, script: str, retries: int = 0) -> str:
    """Queue one attempt whose agent runs this Python in its container."""
    (root / "agent").mkdir(parents=True)
    (root / "agent" / "agent.py").write_text(script)
    queue = Queue(root / "queue")
    job = queue.submit(
        {
            "tasks": [str(TASKS / "chatter-post")],
            "agents": [{"kind": "python", "script": str(root / "agent" / "agent.py")}],
            "retries": retries,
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
        command += [str(tmp_path / "queue"), "run"]
        if CLUSTER is not None:
            command += ["--cluster", CLUSTER.context, "--registry", CLUSTER.registry]
            command += ["--kubeconfig", str(CLUSTER.kubeconfig)]
        process = subprocess.Popen(command, stdout=subprocess.DEVNULL)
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
    if CLUSTER is not None and phase == "start":
        pytest.skip("in a cluster, no program of its own starts the world")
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
    if CLUSTER is None:
        subprocess.run(["docker", "kill", f"{project_name(ident)}-app-1"], check=True)
    else:
        stop = "import os; os.kill(1, 15)"
        kubectl("-n", project_name(ident), "exec", "app", "--", "python", "-c", stop)
    process.wait(120)
    (row,) = Queue(tmp_path / "queue").rows()
    assert row["status"] == "verification_error"
    assert row["result"]["grade"] is None
    assert (folder / "containers.log").stat().st_size > 0
    assert names(ident) == ""


def test_a_lost_agent_container_is_retried_and_not_blamed_on_the_agent(
    tmp_path: Path, supervisor: Any
) -> None:
    ident = submit(tmp_path, "import time; time.sleep(8)", retries=1)
    process = supervisor()
    folder = tmp_path / "queue" / "artifacts" / ident
    wait_for((folder / "agent/output.txt").exists)
    if CLUSTER is None:
        subprocess.run(["docker", "kill", f"{project_name(ident)}-main-1"], check=True)
    else:
        kubectl("-n", project_name(ident), "delete", "pod", "main", "--wait=false")
    process.wait(180)
    lost, again = Queue(tmp_path / "queue").rows()
    assert (lost["status"], lost["result"]["grade"]) == ("verification_error", None)
    # In the new world the same agent ends by itself, having done nothing.
    assert (again["predecessor"], again["status"]) == (ident, "task_failed")
    assert names(ident) == names(again["id"]) == ""


def test_a_half_started_world_is_removed_after_a_kill(
    tmp_path: Path, supervisor: Any
) -> None:
    if CLUSTER is None:
        pytest.skip("the killed engine test covers this for Docker")
    ident = submit(tmp_path, "import time; time.sleep(120)")
    process = supervisor()
    wait_for(lambda: names(ident))
    process.send_signal(signal.SIGKILL)
    process.wait()
    (row,) = asyncio.run(run_queue(tmp_path / "queue"))
    assert row["status"] == "interrupted"
    assert names(ident) == ""


REACH = """
import pathlib, socket
for host, port in [("mcp-server", 8000), ("app", 8080), ("db", 5432)]:
    try:
        socket.create_connection((host, port), timeout=3).close()
        print(host, "open")
    except OSError:
        print(host, "closed")
print("token", pathlib.Path("/var/run/secrets/kubernetes.io").exists())
"""


def test_the_agent_reaches_its_tools_and_nothing_behind_them(
    tmp_path: Path, supervisor: Any
) -> None:
    ident = submit(tmp_path, REACH)
    supervisor().wait(120)
    printed = (tmp_path / "queue/artifacts" / ident / "agent/output.txt").read_text()
    assert printed.split("\n")[:4] == [
        *("mcp-server open", "app closed", "db closed", "token False"),
    ]
    (row,) = Queue(tmp_path / "queue").rows()
    assert row["status"] == "task_failed"  # it did nothing, so it earns nothing
