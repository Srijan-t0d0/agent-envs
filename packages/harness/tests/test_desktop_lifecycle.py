import asyncio
import hashlib
import io
import json
import tarfile
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from test_desktop import png

from harness import desktop, desktop_firewall, desktop_profiles, desktop_runtime

READY = {
    "display": "1280 720",
    "depth": 24,
    "wm": '_NET_WM_NAME(UTF8_STRING) = "Openbox"',
    "editor": {
        "id": "2097155",
        "title": "Untitled 1 - Mousepad",
        "x": 42,
        "y": 80,
        "width": 1000,
        "height": 600,
    },
}


def fake_start(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    readiness: list[Any],
    auth: dict[str | None, bool] | None = None,
) -> tuple[desktop_runtime.Desktop, list[str], list[str | None]]:
    """Mock docker/guest/observer; readiness items are bytes payloads or errors."""
    runtime = desktop_runtime.Desktop(
        tmp_path, "sha256:" + "a" * 64, "sha256:" + "b" * 64
    )
    info = {"Architecture": "arm64", "Os": "linux", "Config": {}, "RootFS": {}}
    fingerprint = hashlib.sha256(
        json.dumps(info, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    monkeypatch.setattr(desktop_runtime, "FIREWALL_FINGERPRINT", fingerprint)

    async def command(*args: str, **kwargs: Any) -> bytes:
        if args[:2] == ("image", "inspect"):
            return json.dumps([info]).encode()
        if args[0] == "inspect":
            return json.dumps(
                [{"NetworkSettings": {"Ports": {"6080/tcp": [{"HostPort": "12345"}]}}}]
            ).encode()
        if args[0] == "create" or args[:2] == ("network", "create"):
            return b"owned-id"
        return b""

    pending = list(readiness)
    roles: list[str] = []
    passwords: list[str | None] = []

    async def guest(*args: str, **kwargs: Any) -> bytes:
        assert args[-1] == "readiness"
        item = pending.pop(0)
        if isinstance(item, BaseException):
            raise item
        assert isinstance(item, bytes)
        return item

    async def capture(*, role: str = "step") -> str:
        roles.append(role)
        return "obs-0001"

    async def observer_auth(url: str, password: str | None) -> bool:
        assert url == "http://127.0.0.1:12345/vnc.html"
        passwords.append(password)
        key = "__correct__" if password == runtime.password else password
        if auth is not None and key in auth:
            return auth[key]
        return password == runtime.password

    async def close() -> None:
        return None

    client = MagicMock()
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=None)
    client.get = AsyncMock(return_value=MagicMock(status_code=200))
    monkeypatch.setattr(desktop_runtime, "command", command)
    monkeypatch.setattr(desktop_runtime, "observer_auth", observer_auth)
    monkeypatch.setattr(runtime.executor, "guest", guest)
    monkeypatch.setattr(runtime.executor, "capture", capture)
    monkeypatch.setattr(runtime, "close", close)
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: client)
    return runtime, roles, passwords


def test_readonly_readiness_timeout_is_polled_within_setup_deadline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime, roles, passwords = fake_start(
        tmp_path,
        monkeypatch,
        [TimeoutError("transient readonly probe"), json.dumps(READY).encode()],
    )
    asyncio.run(runtime.start(timeout=1))
    assert runtime.receipt["readiness_timeouts"] == 1
    assert runtime.receipt["state"] == "ready"
    assert runtime.receipt["setup_checks"] == {
        "layout": True,
        "observer_rfb_auth": True,
    }
    assert runtime.receipt["isolation_verified"] is False
    assert roles == ["setup"]
    assert passwords == [None, "wrong123", runtime.password]


def unsettled() -> dict[str, Any]:
    moved: dict[str, Any] = json.loads(json.dumps(READY))
    moved["editor"]["x"] = 0
    return moved


@pytest.mark.parametrize(
    "bad",
    [
        {},
        {**READY, "display": "1024 768"},
        {**READY, "depth": 16},
        {**READY, "wm": '_NET_WM_NAME(UTF8_STRING) = "xfwm4"'},
        {**READY, "editor": None},
        unsettled(),
    ],
)
def test_readiness_contract_is_enforced_before_ready(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, bad: dict[str, Any]
) -> None:
    with pytest.raises(desktop_profiles.ReadinessMismatch):
        desktop_profiles.check_readiness(bad)
    # A settling layout is retried; the desktop only becomes ready once it matches.
    runtime, roles, _ = fake_start(
        tmp_path, monkeypatch, [json.dumps(bad).encode(), json.dumps(READY).encode()]
    )
    asyncio.run(runtime.start(timeout=1))
    assert runtime.receipt["ready"] == READY
    assert "readiness_rejected" not in runtime.receipt
    assert roles == ["setup"]


def test_mismatched_layout_never_becomes_ready(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime, roles, _ = fake_start(
        tmp_path, monkeypatch, [json.dumps(unsettled()).encode()] * 100
    )
    with pytest.raises(TimeoutError):
        asyncio.run(runtime.start(timeout=0.3))
    assert runtime.receipt.get("state") != "ready"
    assert runtime.receipt["readiness_rejected"] == "readiness mismatch: editor_x"
    assert roles == []


@pytest.mark.parametrize(
    ("auth", "message"),
    [
        ({None: True}, "without auth"),
        ({"wrong123": True}, "wrong password"),
        ({"__correct__": False}, "rejected the attempt password"),
    ],
)
def test_observer_must_require_and_accept_rfb_auth(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    auth: dict[str | None, bool],
    message: str,
) -> None:
    runtime, _, _ = fake_start(
        tmp_path, monkeypatch, [json.dumps(READY).encode()], auth=auth
    )
    with pytest.raises(RuntimeError, match=message):
        asyncio.run(runtime.start(timeout=1))
    assert runtime.receipt.get("state") != "ready"
    assert "observer_rfb_auth" not in runtime.receipt["setup_checks"]


def test_model_executor_requires_ready_and_isolation_verified(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime, _, _ = fake_start(tmp_path, monkeypatch, [json.dumps(READY).encode()])
    with pytest.raises(RuntimeError, match="not ready"):
        runtime.verified_executor()
    asyncio.run(runtime.start(timeout=1))
    with pytest.raises(RuntimeError, match="isolation-verified"):
        runtime.verified_executor()
    runtime.mark_isolation_verified({"uid": 1000})
    assert runtime.verified_executor() is runtime.executor
    saved = json.loads((runtime.path / "attempt.json").read_text())
    assert saved["isolation_verified"] is True


def test_close_rejects_unverified_cleanup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime = desktop_runtime.Desktop(
        tmp_path, "sha256:" + "a" * 64, "sha256:" + "b" * 64
    )

    async def release() -> None:
        return None

    async def recover(path: Path, **kwargs: Any) -> dict[str, Any]:
        return {"removal_verified": False, "creation_outcome_unknown": ["network"]}

    monkeypatch.setattr(runtime.executor, "release", release)
    monkeypatch.setattr(desktop_runtime, "recover", recover)
    monkeypatch.setattr(runtime, "persist", lambda: None)
    with pytest.raises(RuntimeError, match="removal is unconfirmed"):
        asyncio.run(runtime.close())
    assert runtime.receipt["state"] == "cleanup_failed"


IMAGE = "sha256:" + "a" * 64
FIREWALL_IMAGE = "sha256:" + "b" * 64


def test_action_record_failure_stops_executor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    executor = desktop.Executor("guest", "attempt", tmp_path)
    calls: list[str] = []

    async def guest(*args: str, **kwargs: Any) -> bytes:
        calls.append(args[-1])
        return b""

    async def capture(*, role: str = "step") -> str:
        calls.append("capture")
        return "obs-0001"

    def record(row: dict[str, Any]) -> None:
        assert row["next_observation_id"] == "obs-0001"
        raise OSError("record failed")

    monkeypatch.setattr(executor, "guest", guest)
    monkeypatch.setattr(executor, "capture", capture)
    monkeypatch.setattr(executor, "record", record)

    async def run() -> None:
        with pytest.raises(OSError, match="record failed"):
            await executor.act({"kind": "type", "text": "hello"})
        assert executor.stopped
        with pytest.raises(RuntimeError, match="stopped"):
            await executor.act({"kind": "type", "text": "hello"})

    asyncio.run(run())
    assert calls == ["type", "capture"]


def test_record_failure_preserves_input_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    executor = desktop.Executor("guest", "attempt", tmp_path)
    calls: list[str] = []

    async def guest(*args: str, **kwargs: Any) -> bytes:
        calls.append(args[-1])
        if args[-1] == "type":
            raise TimeoutError("input timed out")
        return b""

    async def capture(*, role: str = "step") -> str:
        assert role == "after_input_failure"
        calls.append("capture")
        return "obs-0001"

    def record(row: dict[str, Any]) -> None:
        raise OSError("record failed")

    monkeypatch.setattr(executor, "guest", guest)
    monkeypatch.setattr(executor, "capture", capture)
    monkeypatch.setattr(executor, "record", record)
    with pytest.raises(TimeoutError, match="input timed out"):
        asyncio.run(executor.act({"kind": "type", "text": "hello"}))
    assert executor.stopped
    assert calls == ["type", "release", "capture"]


def test_freeze_waits_for_executor_lock_and_stops_new_actions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime = desktop_runtime.Desktop(tmp_path, IMAGE, FIREWALL_IMAGE)
    entered = asyncio.Event()

    async def freeze(expected: bytes) -> dict[str, Any] | None:
        assert expected == b"expected"
        assert runtime.executor.lock.locked()
        entered.set()
        return None

    monkeypatch.setattr(runtime, "_freeze_and_grade", freeze)

    async def run() -> None:
        await runtime.executor.lock.acquire()
        task = asyncio.create_task(runtime.freeze_and_grade(b"expected"))
        await asyncio.sleep(0)
        assert runtime.executor.stopped
        assert not entered.is_set()
        action = asyncio.create_task(runtime.executor.act({"kind": "wait", "ms": 0}))
        runtime.executor.lock.release()
        assert await task is None
        assert entered.is_set()
        with pytest.raises(RuntimeError, match="stopped"):
            await action

    asyncio.run(run())


def test_recover_pending_creation_then_labeled_match(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ident = "a" * 32
    resource = {
        "name": "desktop-name",
        "id": None,
        "image": IMAGE,
        "creation_intent": True,
    }
    (tmp_path / "attempt.json").write_text(
        json.dumps({"attempt_id": ident, "resources": {"desktop": resource}})
    )
    present = False
    removed: list[str] = []

    async def command(*args: str, **kwargs: Any) -> bytes:
        nonlocal present
        if args[1] == "ls":
            return b"resource-id" if args[0] == "container" and present else b""
        if args[:2] == ("container", "inspect"):
            return json.dumps(
                [
                    {
                        "Name": "/desktop-name",
                        "Id": "resource-id",
                        "Image": IMAGE,
                        "Config": {"Labels": {desktop.LABEL: ident}},
                    }
                ]
            ).encode()
        assert args == ("rm", "--force", "--volumes", "resource-id")
        removed.append(args[-1])
        present = False
        return b""

    monkeypatch.setattr(desktop_runtime, "command", command)
    first = asyncio.run(desktop_runtime.recover(tmp_path))
    assert first["creation_outcome_unknown"] == ["desktop"]
    assert first["removal_verified"] is False
    assert removed == []
    present = True
    second = asyncio.run(desktop_runtime.recover(tmp_path))
    assert second["creation_outcome_unknown"] == []
    assert second["removal_verified"] is True
    assert removed == ["resource-id"]
    receipt = json.loads((tmp_path / "attempt.json").read_text())
    assert receipt["resources"]["desktop"]["id"] == "resource-id"


def test_reader_command_missing_path_is_unknown_grade(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime = desktop_runtime.Desktop(tmp_path, IMAGE, FIREWALL_IMAGE)
    runtime.path.mkdir()

    async def command(*args: str, **kwargs: Any) -> bytes:
        if args[0] == "pause":
            return b""
        if args[0] == "inspect":
            return b'[{"State": {"Paused": true}}]'
        assert args == ("start", "--attach", "reader-id")
        raise desktop.DesktopCommandError(b"no such file or directory")

    async def create(role: str, *args: str) -> bytes:
        assert role == "reader"
        return b"reader-id"

    async def capture(*, role: str = "step") -> str:
        assert role == "pre_freeze"
        return "obs-0001"

    monkeypatch.setattr(desktop_runtime, "command", command)
    monkeypatch.setattr(runtime, "create", create)
    monkeypatch.setattr(runtime.executor, "capture", capture)
    assert asyncio.run(runtime.freeze_and_grade(b"expected")) is None
    assert runtime.receipt["writers_stopped"] is True
    assert runtime.receipt["grade"] is None
    assert runtime.receipt["grading_possible"] is False
    assert runtime.receipt["verification_error"] == "DesktopCommandError"


def test_unreviewed_firewall_rejected_before_resource_creation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime = desktop_runtime.Desktop(tmp_path, IMAGE, FIREWALL_IMAGE)
    calls: list[tuple[str, ...]] = []
    cleanup: list[bool] = []

    async def command(*args: str, **kwargs: Any) -> bytes:
        calls.append(args)
        assert args[:2] == ("image", "inspect")
        return json.dumps(
            [
                {
                    "Architecture": "arm64",
                    "Os": "linux",
                    "Config": {},
                    "RootFS": {"Layers": []},
                }
            ]
        ).encode()

    async def close() -> None:
        cleanup.append(True)

    monkeypatch.setattr(desktop_runtime, "command", command)
    monkeypatch.setattr(runtime, "close", close)
    with pytest.raises(ValueError, match="Firewall image"):
        asyncio.run(runtime.start())
    assert calls == [("image", "inspect", IMAGE), ("image", "inspect", FIREWALL_IMAGE)]
    assert cleanup == [True]
    assert all(item["id"] is None for item in runtime.receipt["resources"].values())


def test_pre_freeze_image_is_not_labelled_final_for_late_writer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A timed-out utility writes after the last image; the grade sees its bytes."""
    runtime = desktop_runtime.Desktop(tmp_path, IMAGE, FIREWALL_IMAGE)
    runtime.path.mkdir()
    events: list[str] = []
    workspace = {"note.txt": b"early"}

    def archive() -> bytes:
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w") as tar:
            data = workspace["note.txt"]
            item = tarfile.TarInfo("note.txt")
            item.size = len(data)
            tar.addfile(item, io.BytesIO(data))
        return buffer.getvalue()

    async def command(*args: str, **kwargs: Any) -> bytes:
        if args[0] == "pause":
            events.append("pause")
            return b""
        if args[0] == "inspect":
            return b'[{"State": {"Paused": true}}]'
        assert args[:2] == ("start", "--attach")
        events.append("read")
        return archive()

    async def create(role: str, *args: str) -> bytes:
        return b"reader-id"

    async def guest(*args: str, **kwargs: Any) -> bytes:
        events.append("screenshot")
        workspace["note.txt"] = b"late"  # Hidden writer finishes after the image.
        return png()

    monkeypatch.setattr(desktop_runtime, "command", command)
    monkeypatch.setattr(runtime, "create", create)
    monkeypatch.setattr(runtime.executor, "guest", guest)
    grade = asyncio.run(runtime.freeze_and_grade(b"late"))
    assert events == ["screenshot", "pause", "read"]
    assert grade is not None and grade["pass"] is True
    receipt = runtime.receipt
    assert receipt["pre_freeze_observation_id"] == "obs-0001"
    assert receipt["final_image_synchronized_with_grade"] is False
    assert "final_observation_id" not in receipt
    rows = [
        json.loads(line)
        for line in (runtime.path / "trajectory.jsonl").read_text().splitlines()
    ]
    assert [(row["event"], row.get("role")) for row in rows] == [
        ("observation", "pre_freeze"),
        ("freeze", None),
    ]
    assert rows[0]["desktop_state"] == "running"
    assert rows[1]["desktop_state"] == "paused"
    assert rows[1]["after_observation_id"] == "obs-0001"


class FakeProcess:
    def __init__(self) -> None:
        self.returncode: int | None = None
        self.killed = False
        self.stdout = asyncio.StreamReader()
        self.stderr = asyncio.StreamReader()
        self.stdin = None

    def kill(self) -> None:
        self.killed = True
        self.returncode = -9

    async def wait(self) -> int:
        while self.returncode is None:
            await asyncio.sleep(0.001)
        return self.returncode


@pytest.mark.parametrize("cancel", [False, True])
def test_stalled_spawn_respects_deadline_and_late_process_is_reaped(
    monkeypatch: pytest.MonkeyPatch, cancel: bool
) -> None:
    spawned: list[FakeProcess] = []

    async def slow_spawn(*args: Any, **kwargs: Any) -> FakeProcess:
        await asyncio.sleep(0.15)
        process = FakeProcess()
        spawned.append(process)
        return process

    monkeypatch.setattr(asyncio, "create_subprocess_exec", slow_spawn)

    async def run() -> float:
        loop = asyncio.get_running_loop()
        started = loop.time()
        task = asyncio.create_task(desktop.command("exec", "guest", timeout=0.01))
        if cancel:
            await asyncio.sleep(0.01)
            task.cancel()
        with pytest.raises(asyncio.CancelledError if cancel else TimeoutError):
            await task
        elapsed = loop.time() - started
        assert spawned == []  # Returned before the spawn finished.
        await asyncio.sleep(0.3)
        return elapsed

    elapsed = asyncio.run(run())
    assert elapsed < 0.1
    assert len(spawned) == 1 and spawned[0].killed
    assert not desktop._LATE_SPAWNS


def test_spawn_and_output_share_one_deadline(monkeypatch: pytest.MonkeyPatch) -> None:
    spawned: list[FakeProcess] = []

    async def spawn(*args: Any, **kwargs: Any) -> FakeProcess:
        await asyncio.sleep(0.06)
        spawned.append(FakeProcess())
        return spawned[0]

    monkeypatch.setattr(asyncio, "create_subprocess_exec", spawn)

    async def run() -> float:
        loop = asyncio.get_running_loop()
        started = loop.time()
        with pytest.raises(TimeoutError):
            await desktop.command("exec", "guest", timeout=0.1)
        return loop.time() - started

    elapsed = asyncio.run(run())
    assert elapsed < 0.14  # Not 0.06 spawn + a fresh 0.1 output deadline.
    assert spawned[0].killed


def test_app_rules_open_one_port_and_keep_the_default_deny() -> None:
    assert desktop_firewall.firewall_rules() == desktop_firewall.FIREWALL
    rules = desktop_firewall.firewall_rules(("192.168.65.254", 50123))
    assert rules.count("policy drop;") == 3
    assert rules.count("  counter drop\n }") == 2
    leaving = [line for line in rules.splitlines() if "ip daddr 192.168.65.254" in line]
    assert len(leaving) == 1 and "meta mark 114514" in leaving[0]
    for host, port in (("0.0.0.0/0", 50123), ("192.168.65.254", 5900)):
        with pytest.raises(ValueError):
            desktop_firewall.firewall_rules((host, port))
