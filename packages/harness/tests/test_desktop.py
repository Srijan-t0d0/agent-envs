import asyncio
import io
import json
import struct
import tarfile
import zlib
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from harness import desktop, desktop_files, desktop_runtime
from harness.code_container import WorkerProtocolError


def png(width: int = 1280, height: int = 720) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + kind
            + data
            + struct.pack(">I", zlib.crc32(kind + data))
        )

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    pixels = zlib.compress((b"\0" + b"\0" * (width * 3)) * height)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", pixels)
        + chunk(b"IEND", b"")
    )


def archive(entries: list[tuple[str, bytes, bytes]]) -> bytes:
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode="w") as tar:
        for name, content, kind in entries:
            info = tarfile.TarInfo(name)
            info.type = kind
            if kind == tarfile.REGTYPE:
                info.size = len(content)
                tar.addfile(info, io.BytesIO(content))
            else:
                info.linkname = "elsewhere"
                tar.addfile(info)
    return output.getvalue()


@pytest.mark.parametrize(
    "value",
    [
        {"kind": "click", "x": 1279, "y": 719},
        {"kind": "type", "text": "quote ' \"\n雪\t"},
        {"kind": "type", "text": "a" * 4000},
        {"kind": "press", "key": "Control+S"},
        {"kind": "scroll", "x": 0, "y": 0, "steps": -8},
        {"kind": "scroll", "x": 1279, "y": 719, "steps": 8},
        {"kind": "wait", "ms": 0},
        {"kind": "wait", "ms": 1000},
    ],
)
def test_valid_actions(value: dict[str, Any]) -> None:
    assert desktop.ACTION.validate_python(value).model_dump() == value


@pytest.mark.parametrize(
    "value",
    [
        {"kind": "click", "x": 0, "y": 0, "extra": 1},
        {"kind": "click", "x": True, "y": 0},
        {"kind": "click", "x": 1280, "y": 0},
        {"kind": "click", "x": 0, "y": 720},
        {"kind": "click", "x": -1, "y": 0},
        {"kind": "type", "text": "a" * 4001},
        {"kind": "type", "text": "\x00"},
        {"kind": "type", "text": "\x1b"},
        {"kind": "type", "text": "\x7f"},
        {"kind": "type", "text": "\ud800"},
        {"kind": "press", "key": "ctrl+s"},
        {"kind": "scroll", "x": 0, "y": 0, "steps": 0},
        {"kind": "scroll", "x": 0, "y": 0, "steps": -9},
        {"kind": "scroll", "x": 0, "y": 0, "steps": 9},
        {"kind": "scroll", "x": 1280, "y": 0, "steps": 1},
        {"kind": "wait", "ms": -1},
        {"kind": "wait", "ms": 1001},
        {"kind": "wait", "ms": True},
        {"kind": "unknown"},
    ],
)
def test_invalid_actions(value: dict[str, Any]) -> None:
    with pytest.raises((ValidationError, UnicodeEncodeError)):
        desktop.ACTION.validate_python(value)


def test_grade_exact_bytes_and_utf8() -> None:
    data = archive([("note.txt", "雪\n".encode(), tarfile.REGTYPE)])
    assert desktop_files.grade_archive(data, "雪\n".encode()) == {
        "pass": True,
        "source": "independent_host_bytes",
        "bytes": 4,
        "content_utf8": "雪\n",
    }
    assert desktop_files.grade_archive(data, "雪".encode())["pass"] is False
    with pytest.raises(UnicodeDecodeError):
        desktop_files.grade_archive(
            archive([("note.txt", b"\xff", tarfile.REGTYPE)]), b"\xff"
        )


@pytest.mark.parametrize(
    "entries",
    [
        [],
        [("note.txt", b"", tarfile.DIRTYPE)],
        [("note.txt", b"", tarfile.SYMTYPE)],
        [("../note.txt", b"ok", tarfile.REGTYPE)],
        [("/note.txt", b"ok", tarfile.REGTYPE)],
        [("note.txt", b"x" * (desktop_files.MAX_FILE + 1), tarfile.REGTYPE)],
        [("note.txt", b"ok", tarfile.REGTYPE), ("other", b"", tarfile.REGTYPE)],
    ],
)
def test_grade_rejects_unsafe_archives(entries: list[tuple[str, bytes, bytes]]) -> None:
    with pytest.raises(ValueError):
        desktop_files.grade_archive(archive(entries), b"ok")


def test_grade_rejects_oversize_archive() -> None:
    with pytest.raises(ValueError):
        desktop_files.grade_archive(b"x" * 65537, b"")


def test_capture_geometry_and_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    executor = desktop.Executor("guest", "attempt-1", tmp_path)
    image = png()

    async def guest(*args: str, **kwargs: Any) -> bytes:
        assert args == ("/usr/bin/python3", "/opt/desktop/guest.py", "screenshot")
        return image

    monkeypatch.setattr(executor, "guest", guest)
    assert asyncio.run(executor.capture()) == "obs-0001"
    assert (tmp_path / "obs-0001.png").read_bytes() == image
    row = json.loads((tmp_path / "trajectory.jsonl").read_text())
    assert (row["attempt_id"], row["action_sequence"], row["coordinate_space"]) == (
        "attempt-1",
        0,
        "desktop_pixels",
    )
    assert row["display"] == row["image_dimensions"] == {"width": 1280, "height": 720}
    image = png(1279, 720)
    with pytest.raises(WorkerProtocolError):
        asyncio.run(executor.capture())
    assert executor.observations == 1


def test_dispatch_literal_input_and_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[tuple[str, ...], dict[str, Any]]] = []
    image = png()

    async def command(*args: str, **kwargs: Any) -> bytes:
        calls.append((args, kwargs))
        return image if args[-1] == "screenshot" else b""

    monkeypatch.setattr(desktop, "command", command)
    executor = desktop.Executor("guest", "attempt-1", tmp_path)
    text = "'\"; $(bad)\n雪"

    async def run() -> None:
        actions: list[dict[str, Any]] = [
            {"kind": "click", "x": 1279, "y": 719},
            {"kind": "type", "text": text},
            {"kind": "press", "key": "Shift+Tab"},
            {"kind": "scroll", "x": 2, "y": 3, "steps": -2},
            {"kind": "wait", "ms": 0},
        ]
        for action in actions:
            await executor.act(action)

    asyncio.run(run())
    dispatched = [(args, kw["data"]) for args, kw in calls if args[-1] != "screenshot"]
    assert dispatched == [
        (
            (
                "exec",
                "guest",
                "xdotool",
                "mousemove",
                "1279",
                "719",
                "click",
                "1",
            ),
            None,
        ),
        (
            (
                "exec",
                "-i",
                "guest",
                "/usr/bin/python3",
                "/opt/desktop/guest.py",
                "type",
            ),
            text.encode(),
        ),
        (("exec", "guest", "xdotool", "key", "--clearmodifiers", "shift+Tab"), None),
        (
            (
                "exec",
                "guest",
                "xdotool",
                "mousemove",
                "2",
                "3",
                "click",
                "--repeat",
                "2",
                "--delay",
                "30",
                "4",
            ),
            None,
        ),
    ]
    rows = [
        json.loads(line)
        for line in (tmp_path / "trajectory.jsonl").read_text().splitlines()
    ]
    actions = [row for row in rows if row["event"] == "action"]
    assert [row["action_sequence"] for row in actions] == [1, 2, 3, 4, 5]
    assert all(
        row["attempt_id"] == "attempt-1" and row["coordinate_space"] == "desktop_pixels"
        for row in rows
    )
    assert [row["next_observation_id"] for row in actions] == [
        f"obs-{n:04d}" for n in range(1, 6)
    ]
    assert all(
        row["execution"]
        == {"status": "operation_returned", "application_success": None}
        for row in actions
    )


@pytest.mark.parametrize("cancel", [False, True])
def test_uncertain_input_is_not_replayed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cancel: bool
) -> None:
    calls: list[tuple[str, ...]] = []
    entered = asyncio.Event()
    image = png()
    executor = desktop.Executor("guest", "attempt-1", tmp_path, operation_timeout=0.02)

    async def guest(*args: str, **kwargs: Any) -> bytes:
        calls.append(args)
        if args[-1] == "screenshot":
            return image
        if args[-1] == "release":
            return b""
        entered.set()
        await asyncio.Event().wait()
        return b""

    monkeypatch.setattr(executor, "guest", guest)

    async def run() -> None:
        task = asyncio.create_task(executor.act({"kind": "type", "text": "hello"}))
        await entered.wait()
        if cancel:
            task.cancel()
        with pytest.raises(asyncio.CancelledError if cancel else TimeoutError):
            await task
        with pytest.raises(RuntimeError, match="stopped"):
            await executor.act({"kind": "type", "text": "hello"})

    asyncio.run(run())
    assert [args[-1] for args in calls] == ["type", "release", "screenshot"]
    rows = [
        json.loads(line)
        for line in (tmp_path / "trajectory.jsonl").read_text().splitlines()
    ]
    assert rows[0]["event"] == "observation"
    assert rows[0]["role"] == "after_input_failure"
    assert rows[1]["execution"]["status"] == "unknown"
    assert rows[1]["next_observation_id"] == rows[0]["observation_id"]
    assert executor.stopped


def test_close_cleans_up_after_release_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime = desktop_runtime.Desktop(
        tmp_path, "sha256:" + "a" * 64, "sha256:" + "b" * 64
    )
    calls = []

    async def release() -> None:
        calls.append("release")
        raise OSError("artifact or guest failure")

    async def recover(path: Path, **kwargs: Any) -> dict[str, Any]:
        calls.append("recover")
        return {"removal_verified": True}

    def persist() -> None:
        calls.append("persist")
        raise OSError("artifact write failed")

    monkeypatch.setattr(runtime.executor, "release", release)
    monkeypatch.setattr(desktop_runtime, "recover", recover)
    monkeypatch.setattr(runtime, "persist", persist)
    with pytest.raises(OSError, match="artifact write failed"):
        asyncio.run(runtime.close())
    assert calls == ["release", "recover", "persist"]
    assert runtime.executor.stopped


def test_recover_refuses_wrong_resource_identity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ident = "a" * 32
    resources = {
        role: {"name": role, "id": role + "-id", "image": "image"}
        for role in ("desktop", "firewall", "network")
    }
    (tmp_path / "attempt.json").write_text(
        json.dumps({"attempt_id": ident, "resources": resources})
    )
    removed: list[tuple[str, ...]] = []

    async def command(*args: str, **kwargs: Any) -> bytes:
        if args[1] == "ls":
            return b"candidate" if "--no-trunc" in args else b""
        if args[1] == "inspect":
            kind = args[0]
            detail = {
                "Name": "desktop" if kind == "container" else "network",
                "Id": "wrong-id",
                "Image": "image",
                "Config": {"Labels": {desktop.LABEL: ident}},
                "Labels": {desktop.LABEL: ident},
            }
            return json.dumps([detail]).encode()
        removed.append(args)
        return b""

    monkeypatch.setattr(desktop_runtime, "command", command)
    result = asyncio.run(desktop_runtime.recover(tmp_path))
    assert not removed
    assert not result["removal_verified"]
    assert {error["role"] for error in result["errors"]} == {"desktop", "network"}


TREE = {"in": None, "in/a.txt": b"a", "out": None}


def test_grade_tree_names_every_difference() -> None:
    start = desktop_files.tree_archive(TREE)
    assert desktop_files.grade_tree(start, TREE)["pass"] is True
    moved = {"in": None, "out": None, "out/b.txt": b"a"}
    grade = desktop_files.grade_tree(start, moved)
    assert (grade["pass"], grade["missing"], grade["unexpected"]) == (
        False,
        ["out/b.txt"],
        ["in/a.txt"],
    )
    assert desktop_files.grade_tree(start, {**TREE, "in/a.txt": b"b"})["changed"] == [
        "in/a.txt"
    ]
    # An empty file where a folder belongs is a change, not a match.
    assert desktop_files.grade_tree(start, {**TREE, "out": b""})["changed"] == ["out"]


def test_grade_tree_never_accepts_a_link() -> None:
    linked = archive([("in", b"", tarfile.DIRTYPE), ("in/a.txt", b"", tarfile.SYMTYPE)])
    grade = desktop_files.grade_tree(linked, {"in": None, "in/a.txt": b""})
    assert grade["pass"] is False and grade["unexpected"] == ["in/a.txt"]
