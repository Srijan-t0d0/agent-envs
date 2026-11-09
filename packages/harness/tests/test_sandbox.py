import asyncio
import json
import sys
import uuid
from pathlib import Path
from typing import Any

import pytest

from harness import sandbox as module
from harness.code_container import IsolationError, WorkerProtocolError

IMAGE = "sha256:" + "a" * 64
IDENT = str(uuid.uuid4())


@pytest.mark.parametrize("shared_daemon", [False, True])
def test_start_audits_and_pins_create(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, shared_daemon: bool
) -> None:
    async def scenario() -> None:
        calls: list[tuple[str, ...]] = []
        existing = False
        config = {
            "name": "test",
            "agent": "shell",
            "kits": [module.KIT],
            "state": "running",
            "cpus": 2,
            "memory": "2g",
            "runtime_mounts": [],
            "host_mounts": [],
            "network_policy": {"scope": "sandbox"},
        }
        policy = {
            "rules": [
                {
                    "scope": "sandbox:test",
                    "resource_type": "network",
                    "decision": "deny",
                    "resources": ["**"],
                    "status": "active",
                }
            ]
        }

        async def cli(*args: str, **kwargs: Any) -> bytes:
            nonlocal existing
            calls.append(args)
            if args[:3] == ("sbx", "ls", "--json"):
                return json.dumps(
                    [{"name": "test", "id": IDENT}] if existing else []
                ).encode()
            if args[:3] == ("sbx", "--no-input", "create"):
                assert (
                    json.loads((tmp_path / "intent").read_text())["state"] == "intent"
                )
                existing = True
                return b""
            if args[:2] == ("docker", "info"):
                return b"daemon-id" if shared_daemon else b"host-daemon-id"
            if args[1] == "inspect":
                return json.dumps(config).encode()
            if args[1] == "policy":
                return json.dumps(policy).encode()
            if args[1] == "exec":
                return (IMAGE if "inspect" in args else "daemon-id").encode()
            if args[1] == "rm":
                existing = False
                return b""
            raise AssertionError(args)

        async def transfer(name: str, image: str) -> None:
            assert (name, image) == ("test", IMAGE)

        monkeypatch.setattr(module, "_cli", cli)
        monkeypatch.setattr(module, "_transfer", transfer)
        instance = module.Sandbox("test", IMAGE, tmp_path / "intent")
        if shared_daemon:
            with pytest.raises(IsolationError, match="separate Docker daemon"):
                await instance.start()
            assert await instance.close() == []
            return
        await instance.start()
        create = next(args for args in calls if "create" in args)
        assert create == (
            "sbx",
            "--no-input",
            "create",
            "--name",
            "test",
            "--cpus",
            "2",
            "--memory",
            "2g",
            "--skills",
            "off",
            "--static-mcp",
            "none",
            "--deny-network",
            "**",
            "--no-progress",
            module.KIT,
        )
        assert instance.audit["docker_daemon_id"] == "daemon-id"
        assert await instance.close() == []
        assert json.loads((tmp_path / "intent").read_text())["state"] == "removed"

    asyncio.run(scenario())


def test_identity_and_uncertain_creation(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    async def scenario() -> None:
        calls: list[tuple[str, ...]] = []

        async def cli(*args: str, **kwargs: Any) -> bytes:
            calls.append(args)
            return json.dumps([{"name": "test", "id": str(uuid.uuid4())}]).encode()

        monkeypatch.setattr(module, "_cli", cli)
        instance = module.Sandbox("test", IMAGE)
        instance._attempted, instance.ident = True, IDENT
        assert await instance.close()
        assert not any("rm" in call for call in calls)
        instance.ident = None
        assert "unresolved" in (await instance.close())[0]["message"]
        assert await module.recover_sandbox(tmp_path / "missing", "test", IMAGE)
        target = tmp_path / "target"
        journal = module.Sandbox("test", IMAGE, target)
        journal.ident = IDENT
        journal._record("created")
        original = target.read_bytes()
        link = tmp_path / "link"
        link.symlink_to(target)
        calls.clear()
        assert await module.recover_sandbox(link, "test", IMAGE)
        assert calls == [] and target.read_bytes() == original

    asyncio.run(scenario())


def test_cleanup_requires_confirmation(monkeypatch: pytest.MonkeyPatch) -> None:
    async def scenario() -> None:
        async def cli(*args: str, **kwargs: Any) -> bytes:
            if args[1] == "ls":
                return json.dumps([{"name": "test", "id": IDENT}]).encode()
            return b""

        monkeypatch.setattr(module, "_cli", cli)
        instance = module.Sandbox("test", IMAGE)
        instance._attempted, instance.ident = True, IDENT
        assert "not confirmed" in (await instance.close())[0]["message"]

    asyncio.run(scenario())


@pytest.mark.parametrize("bad", ["mount", "policy"])
def test_rejects_bad_audit(monkeypatch: pytest.MonkeyPatch, bad: str) -> None:
    async def scenario() -> None:
        count = 0

        async def cli(*args: str, **kwargs: Any) -> bytes:
            nonlocal count
            if args[1] == "ls":
                count += 1
                return json.dumps(
                    [] if count == 1 else [{"name": "test", "id": IDENT}]
                ).encode()
            if "create" in args:
                return b""
            if args[1] == "inspect":
                return json.dumps(
                    {
                        "name": "test",
                        "agent": "shell",
                        "kits": [module.KIT],
                        "state": "running",
                        "cpus": 2,
                        "memory": "2g",
                        "runtime_mounts": [],
                        "host_mounts": ["host"] if bad == "mount" else [],
                        "network_policy": {"scope": "sandbox"},
                    }
                ).encode()
            if args[1] == "policy":
                return b'{"rules": []}'
            raise AssertionError(args)

        monkeypatch.setattr(module, "_cli", cli)
        with pytest.raises(IsolationError):
            await module.Sandbox("test", IMAGE).start()

    asyncio.run(scenario())


def test_transfer_failure_and_cancel_reaps_both(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Process:
        def __init__(self, code: int, blocked: bool) -> None:
            self.returncode: int | None = None
            self.code = code
            self.killed = False
            self.stdout = asyncio.StreamReader()
            self.stderr = asyncio.StreamReader()
            if not blocked:
                self.stdout.feed_eof()
                self.stderr.feed_eof()

        def kill(self) -> None:
            self.killed = True
            self.returncode = -9

        async def wait(self) -> int:
            if self.returncode is None:
                self.returncode = self.code
            return self.returncode

    async def scenario(blocked: bool) -> None:
        processes: list[Process] = []

        async def create(*args: str, **kwargs: Any) -> Process:
            process = Process(1 if not processes else 0, blocked)
            processes.append(process)
            return process

        monkeypatch.setattr(asyncio, "create_subprocess_exec", create)
        task = asyncio.create_task(module._transfer("test", IMAGE))
        if blocked:
            while len(processes) < 2:
                await asyncio.sleep(0)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            assert all(p.killed for p in processes)
        else:
            with pytest.raises(IsolationError):
                await task
            assert all(p.returncode is not None for p in processes)

    asyncio.run(scenario(False))
    asyncio.run(scenario(True))


def test_cli_failure_overflow_and_cancellation(monkeypatch: pytest.MonkeyPatch) -> None:
    async def scenario() -> None:
        original = asyncio.create_subprocess_exec
        processes: list[asyncio.subprocess.Process] = []

        async def create(*args: str, **kwargs: Any) -> asyncio.subprocess.Process:
            process = await original(*args, **kwargs)
            processes.append(process)
            return process

        monkeypatch.setattr(asyncio, "create_subprocess_exec", create)
        with pytest.raises(IsolationError):
            await module._cli(sys.executable, "-c", "import sys; sys.exit(2)")
        with pytest.raises(WorkerProtocolError, match="output limit"):
            await module._cli(
                sys.executable,
                "-c",
                "import sys; sys.stdout.write('x' * 10000)",
                cap=10,
            )
        with pytest.raises(WorkerProtocolError, match="output limit"):
            await module._cli(
                sys.executable, "-c", "import sys; sys.stderr.write('x' * 20000)"
            )
        task = asyncio.create_task(
            module._cli(sys.executable, "-c", "import time; time.sleep(60)")
        )
        while len(processes) < 4:
            await asyncio.sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert all(process.returncode is not None for process in processes)

    asyncio.run(scenario())


def test_recovery_preserves_identity_and_rejects_substitution(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    async def scenario() -> None:
        path = tmp_path / "journal"
        instance = module.Sandbox("test", IMAGE, path)
        instance.ident = IDENT
        instance._record("created")
        calls: list[tuple[str, ...]] = []
        current: str | None = str(uuid.uuid4())

        async def cli(*args: str, **kwargs: Any) -> bytes:
            nonlocal current
            calls.append(args)
            if args[1] == "ls":
                return json.dumps(
                    [{"name": "test", "id": current}] if current is not None else []
                ).encode()
            assert args == ("sbx", "rm", "--force", "test")
            current = None
            return b""

        monkeypatch.setattr(module, "_cli", cli)
        assert await module.recover_sandbox(path, "test", IMAGE)
        assert not any("rm" in args for args in calls)
        current = IDENT
        assert await module.recover_sandbox(path, "test", IMAGE) == []
        assert json.loads(path.read_text())["id"] == IDENT
        assert json.loads(path.read_text())["state"] == "removed"
        calls.clear()
        current = str(uuid.uuid4())
        assert await module.recover_sandbox(path, "test", IMAGE) == []
        assert calls == []

    asyncio.run(scenario())


def test_failed_create_remains_unresolved(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    async def scenario() -> None:
        async def cli(*args: str, **kwargs: Any) -> bytes:
            if args[1] == "ls":
                return b"[]"
            raise IsolationError("create failed")

        monkeypatch.setattr(module, "_cli", cli)
        path = tmp_path / "journal"
        instance = module.Sandbox("test", IMAGE, path)
        with pytest.raises(IsolationError, match="create failed"):
            await instance.start()
        assert "unresolved" in (await instance.close())[0]["message"]
        assert (
            "unresolved"
            in (await module.recover_sandbox(path, "test", IMAGE))[0]["message"]
        )
        assert json.loads(path.read_text())["state"] == "intent"

    asyncio.run(scenario())
