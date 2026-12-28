"""Fixed-geometry X11 executor. No browser, model, shell or navigation tools."""

import asyncio
import base64
import json
import math
import os
import sys
import tarfile
from collections.abc import Mapping
from io import BytesIO
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, field_validator

from harness.code_container import png_bytes, read_capped

WIDTH, HEIGHT = 1280, 720
TARGET = "/workspace/note.txt"
MAX_FILE = 16384
MAX_TREE = 1024 * 1024
# Relative POSIX path -> file bytes, or None for a directory.
Tree = Mapping[str, bytes | None]
LABEL = "harness.desktop"


class Action(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Click(Action):
    kind: Literal["click"]
    x: int = Field(ge=0, lt=WIDTH)
    y: int = Field(ge=0, lt=HEIGHT)


class DoubleClick(Action):
    kind: Literal["double_click"]
    x: int = Field(ge=0, lt=WIDTH)
    y: int = Field(ge=0, lt=HEIGHT)


class RightClick(Action):
    kind: Literal["right_click"]
    x: int = Field(ge=0, lt=WIDTH)
    y: int = Field(ge=0, lt=HEIGHT)


class Drag(Action):
    kind: Literal["drag"]
    x: int = Field(ge=0, lt=WIDTH)
    y: int = Field(ge=0, lt=HEIGHT)
    to_x: int = Field(ge=0, lt=WIDTH)
    to_y: int = Field(ge=0, lt=HEIGHT)


class Type(Action):
    kind: Literal["type"]
    text: str = Field(max_length=4000)

    @field_validator("text")
    @classmethod
    def literal_text(cls, value: str) -> str:
        if any(
            (ord(c) < 32 and c not in "\n\t") or 127 <= ord(c) <= 159 for c in value
        ):
            raise ValueError("unsupported control character")
        value.encode("utf-8", errors="strict")
        return value


KEYS = {
    "Enter": "Return",
    "Tab": "Tab",
    "Shift+Tab": "shift+Tab",
    "Escape": "Escape",
    "Backspace": "BackSpace",
    "ArrowUp": "Up",
    "ArrowDown": "Down",
    "ArrowLeft": "Left",
    "ArrowRight": "Right",
    "Control+A": "ctrl+a",
    "Control+S": "ctrl+s",
    "Control+L": "ctrl+l",
    "Control+C": "ctrl+c",
    "Control+X": "ctrl+x",
    "Control+V": "ctrl+v",
    "Control+Z": "ctrl+z",
    "Control+W": "ctrl+w",
    "Alt+Tab": "alt+Tab",
    "Alt+F4": "alt+F4",
    "Alt+ArrowUp": "alt+Up",
    "Alt+ArrowLeft": "alt+Left",
    "F2": "F2",
    "Delete": "Delete",
    "Home": "Home",
    "End": "End",
    "PageUp": "Prior",
    "PageDown": "Next",
}


class Press(Action):
    kind: Literal["press"]
    key: Literal[
        "Enter",
        "Tab",
        "Shift+Tab",
        "Escape",
        "Backspace",
        "ArrowUp",
        "ArrowDown",
        "ArrowLeft",
        "ArrowRight",
        "Control+A",
        "Control+S",
        "Control+L",
        "Control+C",
        "Control+X",
        "Control+V",
        "Control+Z",
        "Control+W",
        "Alt+Tab",
        "Alt+F4",
        "Alt+ArrowUp",
        "Alt+ArrowLeft",
        "F2",
        "Delete",
        "Home",
        "End",
        "PageUp",
        "PageDown",
    ]


class Scroll(Action):
    kind: Literal["scroll"]
    x: int = Field(ge=0, lt=WIDTH)
    y: int = Field(ge=0, lt=HEIGHT)
    steps: int = Field(ge=-8, le=8)

    @field_validator("steps")
    @classmethod
    def nonzero(cls, value: int) -> int:
        if value == 0:
            raise ValueError("nonzero scroll required")
        return value


class Wait(Action):
    kind: Literal["wait"]
    ms: int = Field(ge=0, le=1000)


ACTION = TypeAdapter(
    Annotated[
        Click | DoubleClick | RightClick | Drag | Type | Press | Scroll | Wait,
        Field(discriminator="kind"),
    ]
)
DesktopAction = Click | DoubleClick | RightClick | Drag | Type | Press | Scroll | Wait
# setup: readiness; step: after a returned action; after_input_failure: a timed-out
# guest utility may still be running; pre_freeze: last live image before pause.
ObservationRole = Literal["setup", "step", "after_input_failure", "pre_freeze"]


class DesktopCommandError(RuntimeError):
    def __init__(self, stderr: bytes) -> None:
        super().__init__("Desktop command failed; private diagnostics withheld")
        self.stderr = stderr


# Strong references: a spawn abandoned at its deadline is still owned and reaped.
_LATE_SPAWNS: set[asyncio.Task[None]] = set()


async def _reap_late_spawn(
    creation: asyncio.Task[asyncio.subprocess.Process],
) -> None:
    try:
        process = await creation
    except Exception:  # noqa: BLE001 - a failed spawn owns no process
        return
    if process.returncode is None:
        process.kill()
    async with asyncio.timeout(5):
        await process.wait()


async def command(
    *args: str,
    data: bytes | None = None,
    timeout: float = 10,
    cap: int = 4 * 1024 * 1024,
) -> bytes:
    """One deadline covers spawn, stdin and output; the CLI is always reaped.

    A spawn still pending at the deadline or on cancellation is handed to a
    background reaper, so the caller's deadline holds and a process created late
    is killed rather than leaked.
    """
    deadline = asyncio.get_running_loop().time() + timeout
    creation = asyncio.create_task(
        asyncio.create_subprocess_exec(
            "docker",
            *args,
            stdin=asyncio.subprocess.PIPE
            if data is not None
            else asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    )
    try:
        async with asyncio.timeout_at(deadline):
            process = await asyncio.shield(creation)
    except BaseException:
        reaper = asyncio.create_task(_reap_late_spawn(creation))
        _LATE_SPAWNS.add(reaper)
        reaper.add_done_callback(_LATE_SPAWNS.discard)
        raise
    assert process.stdout is not None and process.stderr is not None
    readers = [
        asyncio.create_task(read_capped(process.stdout, cap)),
        asyncio.create_task(read_capped(process.stderr, 16384)),
    ]
    try:
        async with asyncio.timeout_at(deadline):
            if data is not None:
                assert process.stdin is not None
                process.stdin.write(data)
                await process.stdin.drain()
                process.stdin.close()
            output, _ = await asyncio.gather(*readers)
            if await process.wait() != 0:
                raise DesktopCommandError(readers[1].result())
            return output
    finally:
        for reader in readers:
            reader.cancel()
        await asyncio.gather(*readers, return_exceptions=True)
        if process.returncode is None:
            process.kill()
        async with asyncio.timeout(2):
            await process.wait()


def drag_steps(action: Drag) -> list[str]:
    """Press, move in steps and release: toolkits ignore a drag that jumps."""
    steps = 8
    args = ["mousemove", str(action.x), str(action.y), "sleep", "0.1"]
    args += ["mousedown", "1", "sleep", "0.15"]
    for step in range(1, steps + 1):
        x = action.x + (action.to_x - action.x) * step // steps
        y = action.y + (action.to_y - action.y) * step // steps
        args += ["mousemove", str(x), str(y), "sleep", "0.05"]
    return [*args, "sleep", "0.2", "mouseup", "1"]


class Executor:
    """Only this action surface is passed to a scripted driver."""

    def __init__(
        self,
        container: str,
        attempt_id: str,
        artifacts: Path,
        *,
        operation_timeout: float = 5,
    ) -> None:
        if not math.isfinite(operation_timeout) or operation_timeout <= 0:
            raise ValueError("invalid operation timeout")
        self.container, self.attempt_id, self.artifacts = (
            container,
            attempt_id,
            artifacts,
        )
        self.timeout = operation_timeout
        self.sequence = 0
        self.observations = 0
        self.stopped = False
        self.evidence_errors: list[str] = []
        self.lock = asyncio.Lock()

    def record(self, value: dict[str, Any]) -> None:
        with (self.artifacts / "trajectory.jsonl").open(
            "a", encoding="utf-8"
        ) as stream:
            stream.write(
                json.dumps(
                    {
                        "attempt_id": self.attempt_id,
                        "coordinate_space": "desktop_pixels",
                        "action_sequence": self.sequence,
                        **value,
                    },
                    ensure_ascii=True,
                    allow_nan=False,
                )
                + "\n"
            )
            stream.flush()
            os.fsync(stream.fileno())

    async def guest(self, *args: str, data: bytes | None = None) -> bytes:
        return await command(
            "exec",
            *(["-i"] if data is not None else []),
            self.container,
            *args,
            data=data,
            timeout=self.timeout,
        )

    async def capture(self, *, role: ObservationRole = "step") -> str:
        """Screenshot the running desktop.

        Every observation is live: a paused desktop cannot be screenshotted, so no
        image is synchronized with the frozen file state that is graded.
        """
        raw = await self.guest(
            "/usr/bin/python3", "/opt/desktop/guest.py", "screenshot"
        )
        # Reuse the existing strict fixed-size PNG validator; never scale or crop.
        png_bytes(base64.b64encode(raw).decode("ascii"))
        self.observations += 1
        ident = f"obs-{self.observations:04d}"
        (self.artifacts / f"{ident}.png").write_bytes(raw)
        self.record(
            {
                "event": "observation",
                "observation_id": ident,
                "image": f"{ident}.png",
                "display": {"width": WIDTH, "height": HEIGHT},
                "image_dimensions": {"width": WIDTH, "height": HEIGHT},
                "role": role,
                "desktop_state": "running",
            }
        )
        return ident

    async def release(self) -> None:
        await self.guest("/usr/bin/python3", "/opt/desktop/guest.py", "release")

    async def act(self, value: dict[str, Any]) -> None:
        async with self.lock:
            if self.stopped:
                raise RuntimeError(
                    "Executor is stopped; uncertain input must not be replayed"
                )
            self.sequence += 1
            try:
                action = ACTION.validate_python(value)
            except ValueError:
                self.record({"event": "action", "execution": {"status": "rejected"}})
                raise
            row: dict[str, Any] = {
                "event": "action",
                "parsed_action": action.model_dump(),
                "execution": {"status": "unknown"},
                "next_observation_id": None,
            }
            try:
                async with asyncio.timeout(self.timeout):
                    # No mousemove --sync: it waits for movement, so it hangs until the
                    # deadline when the pointer is already there. X keeps the order.
                    if isinstance(action, Click):
                        await self.guest(
                            "xdotool",
                            "mousemove",
                            str(action.x),
                            str(action.y),
                            "click",
                            "1",
                        )
                    elif isinstance(action, DoubleClick):
                        await self.guest(
                            "xdotool",
                            "mousemove",
                            str(action.x),
                            str(action.y),
                            "click",
                            "--repeat",
                            "2",
                            "--delay",
                            "80",
                            "1",
                        )
                    elif isinstance(action, RightClick):
                        await self.guest(
                            "xdotool",
                            "mousemove",
                            str(action.x),
                            str(action.y),
                            "click",
                            "3",
                        )
                    elif isinstance(action, Drag):
                        await self.guest("xdotool", *drag_steps(action))
                    elif isinstance(action, Type):
                        await self.guest(
                            "/usr/bin/python3",
                            "/opt/desktop/guest.py",
                            "type",
                            data=action.text.encode("utf-8"),
                        )
                    elif isinstance(action, Press):
                        await self.guest(
                            "xdotool", "key", "--clearmodifiers", KEYS[action.key]
                        )
                    elif isinstance(action, Scroll):
                        await self.guest(
                            "xdotool",
                            "mousemove",
                            str(action.x),
                            str(action.y),
                            "click",
                            "--repeat",
                            str(abs(action.steps)),
                            "--delay",
                            "30",
                            "4" if action.steps < 0 else "5",
                        )
                    else:
                        await asyncio.sleep(action.ms / 1000)
                row["execution"] = {
                    "status": "operation_returned",
                    "application_success": None,
                }
                await asyncio.sleep(0.15)
                row["next_observation_id"] = await self.capture()
            except BaseException as error:
                self.stopped = True
                row["error"] = type(error).__name__
                # Input timeout/cancellation can leave guest utilities alive: freeze via lifecycle.
                try:
                    await self.release()
                except Exception:  # noqa: BLE001 - preserve original input failure
                    row["release_failed"] = True
                try:
                    row["next_observation_id"] = await self.capture(
                        role="after_input_failure"
                    )
                except Exception:  # noqa: BLE001 - missing evidence is unknown
                    row["final_evidence_missing"] = True
                raise
            finally:
                original = sys.exception()
                try:
                    self.record(row)
                except OSError as error:
                    self.stopped = True
                    self.evidence_errors.append(type(error).__name__)
                    if original is None:
                        raise


class MissingDesktopFile(ValueError):
    pass


def grade_archive(data: bytes, expected: bytes) -> dict[str, Any]:
    """Only an exact single regular file; do not extract or execute guest content."""
    if len(data) > 65536:
        raise ValueError("archive too large")
    with tarfile.open(fileobj=BytesIO(data), mode="r:") as archive:
        members = archive.getmembers()
        if not members:
            raise MissingDesktopFile("file missing from frozen workspace")
        if len(members) != 1:
            raise ValueError("unexpected archive entries")
        member = members[0]
        if member.name != "note.txt" or not member.isfile() or member.size > MAX_FILE:
            raise ValueError("unexpected file path/type/size")
        file = archive.extractfile(member)
        assert file is not None
        content = file.read(MAX_FILE + 1)
    return {
        "pass": content == expected,
        "source": "independent_host_bytes",
        "bytes": len(content),
        "content_utf8": content.decode("utf-8", errors="strict"),
    }


def tree_archive(tree: Tree) -> bytes:
    """A tar of the starting workspace, unpacked by the guest user before startup."""
    buffer = BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        for path in sorted(tree):
            content = tree[path]
            item = tarfile.TarInfo(path)
            item.uid = item.gid = 1000
            item.mtime = 1_793_448_000  # Fixed, so file dates never vary by attempt.
            if content is None:
                item.type, item.mode = tarfile.DIRTYPE, 0o755
                archive.addfile(item)
            else:
                item.size, item.mode = len(content), 0o644
                archive.addfile(item, BytesIO(content))
    return buffer.getvalue()


def grade_tree(data: bytes, expected: Tree) -> dict[str, Any]:
    """The whole final workspace must equal the expected paths, types and bytes."""
    if len(data) > MAX_TREE:
        raise ValueError("archive too large")
    actual: dict[str, bytes | None] = {}
    irregular = []
    with tarfile.open(fileobj=BytesIO(data), mode="r:") as archive:
        for member in archive.getmembers():
            if member.name in actual or member.name in irregular:
                raise ValueError("duplicate archive entry")
            if member.isdir():
                actual[member.name] = None
            elif member.isfile():
                file = archive.extractfile(member)
                assert file is not None
                actual[member.name] = file.read()
            else:  # A link or device is never what a task asked for.
                irregular.append(member.name)
    missing = sorted(set(expected) - set(actual))
    unexpected = sorted([*(set(actual) - set(expected)), *irregular])
    changed = sorted(
        path for path in set(actual) & set(expected) if actual[path] != expected[path]
    )
    return {
        "pass": not (missing or unexpected or changed),
        "source": "independent_host_tree",
        "entries": len(actual) + len(irregular),
        "missing": missing,
        "unexpected": unexpected,
        "changed": changed,
    }
