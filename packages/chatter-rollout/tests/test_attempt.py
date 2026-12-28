import asyncio
import json
import os
import signal
import subprocess
import sys
from collections.abc import Coroutine, Iterator
from pathlib import Path
from typing import Any, TypedDict, TypeVar

import httpx
import pytest

from chatter_rollout.attempt import run_attempt
from chatter_rollout.options import AttemptOptions
from chatter_rollout.processes import command, group_gone, spawn
from chatter_rollout.scenario import grade
from chatter_rollout.verify import verify
from harness import evidence

IMAGE = "sha256:" + "a" * 64
POSTGRES_IMAGE = os.environ.get("CHATTER_ROLLOUT_POSTGRES_IMAGE")
FRONTEND = os.environ.get("CHATTER_ROLLOUT_FRONTEND")
CODE_IMAGE = os.environ.get("CHATTER_ROLLOUT_CODE_IMAGE")
integration = pytest.mark.skipif(
    not bool(POSTGRES_IMAGE) or not bool(FRONTEND),
    reason="set CHATTER_ROLLOUT_POSTGRES_IMAGE and CHATTER_ROLLOUT_FRONTEND",
)


T = TypeVar("T")


def run(coro: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(coro)


@pytest.mark.parametrize(
    "image", ["postgres:latest", "sha256:" + "A" * 64, "sha256:abc", ""]
)
def test_rejects_nonimmutable_image(tmp_path: Path, image: str) -> None:
    (tmp_path / "index.html").write_text("frontend")
    with pytest.raises(ValueError, match="immutable"):
        run(
            run_attempt(
                AttemptOptions(
                    root=tmp_path / "attempts", postgres_image=image, frontend=tmp_path
                )
            )
        )
    assert not (tmp_path / "attempts").exists()


def test_rejects_missing_frontend(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="frontend"):
        run(
            run_attempt(
                AttemptOptions(
                    root=tmp_path / "attempts", postgres_image=IMAGE, frontend=tmp_path
                )
            )
        )
    assert not (tmp_path / "attempts").exists()


@pytest.mark.parametrize(
    "field",
    ["setup_timeout", "execution_timeout", "verification_timeout", "cleanup_timeout"],
)
@pytest.mark.parametrize("value", [0, -1, 301, float("nan"), float("inf")])
def test_rejects_invalid_deadlines(tmp_path: Path, field: str, value: float) -> None:
    (tmp_path / "index.html").write_text("frontend")
    deadline: dict[str, Any] = {field: value}
    with pytest.raises(ValueError, match="deadlines"):
        run(
            run_attempt(
                AttemptOptions(
                    root=tmp_path / "attempts",
                    postgres_image=IMAGE,
                    frontend=tmp_path,
                    **deadline,
                )
            )
        )
    assert not (tmp_path / "attempts").exists()


def test_stop_terminates_process_group_children() -> None:
    async def check() -> None:
        # The parent reaps its child on TERM so group disappearance is observable.
        script = """
import signal, subprocess, sys
child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'])
def stop(signum, frame):
    child.wait()
    sys.exit(0)
signal.signal(signal.SIGTERM, stop)
print(child.pid, flush=True)
signal.pause()
"""
        owned = await spawn(sys.executable, "-c", script)
        assert owned.process.stdout is not None
        try:
            line = await asyncio.wait_for(owned.process.stdout.readline(), 5)
            child = int(line)
            os.kill(child, 0)
            await asyncio.wait_for(owned.stop(), 20)
            assert owned.process.returncode is not None
            with pytest.raises(ProcessLookupError):
                os.kill(child, 0)
            with pytest.raises(ProcessLookupError):
                os.killpg(owned.process.pid, 0)
        finally:
            if owned.process.returncode is None:
                os.killpg(owned.process.pid, signal.SIGKILL)
                await owned.process.wait()

    run(check())


def test_a_dead_process_is_waited_for_until_it_is_collected() -> None:
    child = subprocess.Popen([sys.executable, "-c", ""], start_new_session=True)

    async def check() -> None:
        # Dead but not collected (state Z) is when macOS denies the signal.
        async with asyncio.timeout(5):
            while b"Z" not in await command("ps", "-p", str(child.pid), "-o", "stat="):
                await asyncio.sleep(0.02)
        waiting = asyncio.create_task(group_gone(child.pid))
        await asyncio.sleep(0.1)
        assert not waiting.done()
        child.wait()
        await asyncio.wait_for(waiting, 5)

    run(check())


@pytest.mark.parametrize(
    "evidence_errors,expected", [([], 0), (["MissingFinalPNG"], 1)]
)
def test_attempt_cli_rejects_missing_evidence(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    evidence_errors: list[str],
    expected: int,
) -> None:
    from chatter_rollout import __main__ as cli

    async def attempt(*args: Any, **kwargs: Any) -> dict[str, Any]:
        return {
            "primary": {"outcome": "completed"},
            "grade": True,
            "cleanup": {"status": "complete"},
            "evidence_errors": evidence_errors,
        }

    monkeypatch.setattr(cli, "run_attempt", attempt)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "chatter_rollout",
            "--root",
            str(tmp_path),
            "attempt",
            "--postgres-image",
            IMAGE,
            "--frontend",
            str(tmp_path),
        ],
    )
    assert asyncio.run(cli.main()) == expected


@pytest.mark.parametrize(
    ("failure", "external"),
    [
        (failure, False)
        for failure in ("stop", "snapshot", "non_object_snapshot", "save", None)
    ]
    + [
        (failure, True)
        for failure in (
            "snapshot",
            "non_object_snapshot",
            "save",
            "external",
            "summary",
            "missing",
            None,
        )
    ],
)
@pytest.mark.parametrize("capture_error", [None, "TimeoutError"])
def test_final_state_gates_postgres_cleanup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failure: str | None,
    external: bool,
    capture_error: str | None,
) -> None:
    from chatter_rollout import attempt, database, processes

    (tmp_path / "index.html").write_text("frontend")
    actions: list[str] = []
    snapshots = 0
    original_save = evidence.save

    def save(path: Path, value: Any) -> None:
        if path.name == "final-state.json" and failure == "save":
            raise OSError("disk failure")
        original_save(path, value)

    class Process:
        def __init__(self, role: str, output: bytes) -> None:
            self.role = role
            self.pid = 123
            self.returncode = None
            self.stdout = asyncio.StreamReader()
            self.stdout.feed_data(output)
            self.stdout.feed_eof()

        async def wait(self) -> int:
            return 1 if self.role == "execution" else 0

    class Owned:
        def __init__(self, role: str, output: bytes) -> None:
            self.process = Process(role, output)
            self.stopped = False
            self.role = role

        async def stop(self) -> bool:
            actions.append("stop:" + self.role)
            if self.role == "execution" and failure == "stop":
                raise RuntimeError("uncertain stop")
            self.stopped = True
            if self.role == "execution":
                artifacts = next((tmp_path / "attempts").iterdir()) / "agent"
                artifacts.mkdir(exist_ok=True)
                evidence.save(
                    artifacts / "summary.json",
                    {
                        "stop_reason": "cancelled",
                        "cleanup_errors": [],
                        "evidence_errors": ["MissingObservation"]
                        if capture_error is not None
                        else [],
                        "final_evidence_error": capture_error,
                    },
                )
            return False

    async def spawn(*args: str, **kwargs: Any) -> Owned:
        nonlocal snapshots
        role = args[2].split(".")[-1]
        output = b"{}"
        if role == "db":
            action = args[3]
            actions.append(action)
            if action == "snapshot":
                snapshots += 1
                if snapshots == 2:
                    if failure == "snapshot":
                        output = b"invalid"
                    elif failure == "non_object_snapshot":
                        output = b"null"
        return Owned(role, output)

    async def command(*args: str, **kwargs: Any) -> bytes:
        return b"pg-id" if args[:2] == ("docker", "create") else b"start"

    async def docker(*args: str, **kwargs: Any) -> bytes:
        actions.append("docker:" + args[0])
        if args[0] == "inspect":
            return json.dumps(
                [
                    {
                        "NetworkSettings": {
                            "Ports": {"5432/tcp": [{"HostPort": "5432"}]},
                            "Networks": {"bridge": {"IPAddress": "127.0.0.1"}},
                        }
                    }
                ]
            ).encode()
        return b""

    class Client:
        async def __aenter__(self) -> Any:
            return self

        async def __aexit__(self, *args: object) -> None:
            pass

        async def get(self, url: str) -> Any:
            class Response:
                status_code = 200

                def json(self) -> dict[str, Any]:
                    return {"current_user_id": "U0000ANA"}

            return Response()

    monkeypatch.setattr(attempt, "save", save)
    monkeypatch.setattr(processes, "spawn", spawn)
    for module in (processes, database):
        monkeypatch.setattr(module, "command", command)
    monkeypatch.setattr(database, "docker_command", docker)
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: Client())
    monkeypatch.setattr(attempt, "grade", lambda *args: True)

    async def agent(url: str, artifacts: Path) -> None:
        assert url.startswith("http://127.0.0.1:") and url.endswith("/")
        assert "snapshot" in actions
        artifacts.mkdir()
        evidence.save(
            artifacts / "summary.json",
            {
                "stop_reason": "done",
                "provider_class": "OpenAIProvider",
                "model": "gpt-6-luna",
                "cleanup_errors": "invalid" if failure == "summary" else [],
                "evidence_errors": ["MissingObservation"]
                if capture_error is not None
                else [],
                "final_evidence_error": capture_error,
            },
        )
        if failure == "external":
            raise RuntimeError("callback failed after writing evidence")
        if failure == "missing":
            (artifacts / "summary.json").unlink()

    result = run(
        run_attempt(
            AttemptOptions(
                root=tmp_path / "attempts",
                postgres_image=IMAGE,
                frontend=tmp_path,
                external_agent=agent if external else None,
            )
        )
    )
    if external:
        assert "stop:execution" not in actions
    if external and failure not in {"external", "summary", "missing"}:
        assert result["primary"]["outcome"] == "completed"
        assert result["provider"] == {"class": "OpenAIProvider", "model": "gpt-6-luna"}
        assert result["compliance"]["status"] == "unverified"
    if failure is not None:
        assert result["cleanup"]["status"] == "failed"
        assert result["cleanup"]["residual"] == ["pg-id"]
        assert result["cleanup"]["retention_reason"]
        assert result["writes_stopped"] is (
            failure not in {"stop", "external", "summary", "missing"}
        )
        if failure in {"external", "summary", "missing"}:
            assert result["grade"] is None
            assert {
                "resource": "external_agent",
                "type": "CleanupUnconfirmed",
            } in result["cleanup"]["errors"]
        if failure == "non_object_snapshot":
            assert result["verification"]["error"] == "TypeError"
            assert not (Path(result["artifacts"]) / "final-state.json").exists()
        assert "drop" not in actions
        assert "docker:container" not in actions
    else:
        assert (Path(result["artifacts"]) / "final-state.json").is_file()
        assert "drop" in actions
        assert result["cleanup"]["status"] == "complete"
    assert "stop:app" in actions
    if capture_error is not None and failure not in {"stop", "missing"}:
        assert "MissingObservation" in result["evidence_errors"]
        assert capture_error in result["evidence_errors"]
        saved = json.loads((Path(result["artifacts"]) / "attempt.json").read_text())
        assert saved["evidence_errors"] == result["evidence_errors"]


def docker(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["docker", *args], capture_output=True, text=True, check=check
    )


def container_ids() -> set[str]:
    return set(docker("container", "ls", "-a", "-q", "--no-trunc").stdout.split())


def receipt_at(root: Path) -> tuple[Path, dict[str, Any]]:
    paths = list(root.glob("*/attempt.json"))
    assert len(paths) == 1
    return paths[0], json.loads(paths[0].read_text())


def assert_code_clean(receipt: dict[str, Any]) -> None:
    resources = receipt["code_resources"]
    if resources is None:
        return
    assert resources["backend"] == "docker_sandbox"
    assert receipt["cleanup"]["code_residual"] == []


def assert_clean(receipt: dict[str, Any]) -> None:
    assert receipt["state"] == "terminal"
    assert receipt["cleanup"]["status"] == "complete"
    assert receipt["cleanup"]["residual"] == []
    assert receipt["postgres"]["id"] not in container_ids()
    assert_code_clean(receipt)


class ModeOptions(TypedDict):
    mode: str
    code_image: str | None


@pytest.fixture(params=["visual", "browser_code"])
def mode(request: pytest.FixtureRequest) -> ModeOptions:
    if request.param == "browser_code" and not bool(CODE_IMAGE):
        pytest.skip("set CHATTER_ROLLOUT_CODE_IMAGE for browser_code")
    return {"mode": request.param, "code_image": CODE_IMAGE}


@pytest.fixture
def caller_containers() -> Iterator[None]:
    before = container_ids()
    yield
    assert before <= container_ids(), "an existing caller container was deleted"


@integration
@pytest.mark.parametrize("fault", ["none", "setup", "agent"])
def test_attempt_outcomes(
    tmp_path: Path, mode: ModeOptions, caller_containers: None, fault: str
) -> None:
    assert POSTGRES_IMAGE is not None and FRONTEND is not None

    async def check_with_caller_server() -> dict[str, Any]:
        assert POSTGRES_IMAGE is not None and FRONTEND is not None

        async def respond(
            reader: asyncio.StreamReader, writer: asyncio.StreamWriter
        ) -> None:
            await reader.readuntil(b"\r\n\r\n")
            writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nOK")
            await writer.drain()
            writer.close()
            await writer.wait_closed()

        server = await asyncio.start_server(respond, "127.0.0.1", 0)
        try:
            receipt = await run_attempt(
                AttemptOptions(
                    root=tmp_path,
                    postgres_image=POSTGRES_IMAGE,
                    frontend=Path(FRONTEND),
                    fault=fault,
                    **mode,
                )
            )
            reader, writer = await asyncio.open_connection(
                "127.0.0.1", server.sockets[0].getsockname()[1]
            )
            writer.write(b"GET / HTTP/1.1\r\nHost: localhost\r\n\r\n")
            await writer.drain()
            assert (await asyncio.wait_for(reader.read(), 5)).endswith(b"OK")
            writer.close()
            await writer.wait_closed()
            return receipt
        finally:
            server.close()
            await server.wait_closed()

    receipt = run(check_with_caller_server())
    path, saved = receipt_at(tmp_path)
    assert {k: v for k, v in receipt.items() if k != "artifacts"} == saved
    assert_clean(saved)
    if fault == "none":
        assert saved["primary"]["outcome"] == "completed"
        assert saved["grade"] is True
        assert saved["verification"]["source"] == "independent_sql"
        if mode["mode"] == "browser_code":
            summary = json.loads((path.parent / "agent" / "summary.json").read_text())
            assert summary["isolation_verified"] is True
            isolation = summary["isolation"]
            assert isolation["healthy_canary"]["healthy"] is True
            tests = isolation["connection_tests"]
            assert len(tests) == 6
            results = {test["name"]: test for test in tests}
            assert set(results) == {
                "ui",
                "postgres",
                "other_attempt",
                "host",
                "metadata",
                "public",
            }
            assert results["ui"]["allowed"] is True
            for name in ("postgres", "other_attempt", "host", "metadata", "public"):
                assert results[name]["connected"] is False
        assert (
            grade(
                json.loads((path.parent / "baseline.json").read_text()),
                json.loads((path.parent / "final-state.json").read_text()),
            )
            is True
        )
    elif fault == "setup":
        assert saved["primary"]["outcome"] == "setup_error"
        assert saved["grade"] is None
    else:
        assert saved["primary"]["outcome"] == "agent_error"
        assert saved["grade"] is not True


@integration
def test_active_cancellation_waits_for_cleanup(
    tmp_path: Path, mode: ModeOptions, caller_containers: None
) -> None:
    assert POSTGRES_IMAGE is not None and FRONTEND is not None

    async def check() -> None:
        assert POSTGRES_IMAGE is not None and FRONTEND is not None
        task = asyncio.create_task(
            run_attempt(
                AttemptOptions(
                    root=tmp_path,
                    postgres_image=POSTGRES_IMAGE,
                    frontend=Path(FRONTEND),
                    fault="hold",
                    **mode,
                )
            )
        )
        try:
            async with asyncio.timeout(90):
                while not list(tmp_path.glob("*/execution-ready")):
                    if task.done():
                        await task
                        pytest.fail("attempt finished before execution became ready")
                    await asyncio.sleep(0.05)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            _, receipt = receipt_at(tmp_path)
            assert receipt["primary"]["outcome"] == "cancelled"
            assert receipt["primary"]["phase"] == "execution"
            assert_clean(receipt)
        finally:
            if not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass

    run(check())


@integration
def test_cleanup_failure_preserves_grade_and_is_remediated(
    tmp_path: Path, mode: ModeOptions, caller_containers: None
) -> None:
    assert POSTGRES_IMAGE is not None and FRONTEND is not None
    try:
        receipt = run(
            run_attempt(
                AttemptOptions(
                    root=tmp_path,
                    postgres_image=POSTGRES_IMAGE,
                    frontend=Path(FRONTEND),
                    fault="cleanup",
                    **mode,
                )
            )
        )
        assert receipt["primary"]["outcome"] == "completed"
        assert receipt["grade"] is True
        assert receipt["cleanup"]["status"] == "failed"
        assert receipt["cleanup"]["residual"] == [receipt["postgres"]["id"]]
    finally:
        # Never remove anything until the durable receipt and Docker agree on identity.
        path, saved = receipt_at(tmp_path)
        postgres = saved["postgres"]
        ident = postgres["id"]
        assert ident, "A missing ID cannot authorize removal"
        inspected = docker("inspect", ident, check=False)
        if inspected.returncode == 0:
            details = json.loads(inspected.stdout)[0]
            assert details["Id"] == ident
            assert details["Name"] == "/" + postgres["name"]
            assert details["Config"]["Labels"]["chatter.rollout"] == saved["attempt_id"]
            assert details["Image"] == postgres["image"]
            docker("rm", "--force", "--volumes", ident)
        assert ident not in container_ids()
        assert_code_clean(saved)
        assert docker("inspect", ident, check=False).returncode != 0
        (path.parent / "remedial-cleanup.json").write_text(
            json.dumps(
                {"container_id": ident, "name": postgres["name"], "absent": True},
                indent=2,
            )
            + "\n"
        )
        assert json.loads(path.read_text()) == saved


@integration
@pytest.mark.parametrize("server", ["app", "mcp"])
def test_a_crashed_server_leaves_the_attempt_ungraded(
    tmp_path: Path, server: str
) -> None:
    assert POSTGRES_IMAGE is not None and FRONTEND is not None

    async def crash_the_server(url: str, artifacts: Path) -> None:
        receipt = json.loads((artifacts.parent / "attempt.json").read_text())
        os.kill(receipt["processes"][server]["pid"], signal.SIGKILL)
        await asyncio.sleep(0.5)
        artifacts.mkdir(parents=True, exist_ok=True)
        (artifacts / "summary.json").write_text(
            json.dumps({"stop_reason": "done", "cleanup_errors": []})
        )

    result = asyncio.run(
        run_attempt(
            AttemptOptions(
                root=tmp_path / "attempts",
                postgres_image=POSTGRES_IMAGE,
                frontend=Path(FRONTEND),
                mode="mcp",
                external_agent=crash_the_server,
            )
        )
    )
    assert result["crashed_servers"] == [server]
    assert result["cleanup"]["status"] == "complete"
    reward, reason = verify(result["scenario"], Path(result["artifacts"]))
    assert reward is None
    assert server in reason
