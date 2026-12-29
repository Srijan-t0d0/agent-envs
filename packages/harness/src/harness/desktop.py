"""Fixed-geometry X11 executor. No browser, model, shell or navigation tools."""

import asyncio
import json
import math
import os
import sys
from pathlib import Path
from typing import Annotated, Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, field_validator

from harness.docker_cli import read_capped
from harness.png import HEIGHT, WIDTH, check_png

TARGET = "/workspace/note.txt"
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


# Every key the model may press, and what xdotool calls it.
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
    key: str = Field(json_schema_extra={"enum": list(KEYS)})

    @field_validator("key")
    @classmethod
    def known(cls, value: str) -> str:
        if value not in KEYS:
            raise ValueError("unsupported key")
        return value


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


def input_args(
    action: Click | DoubleClick | RightClick | Drag | Press | Scroll,
) -> list[str]:
    """xdotool arguments for one action.

    No mousemove --sync: it waits for movement, so it hangs until the deadline when
    the pointer is already there. X keeps the order.
    """
    if isinstance(action, Press):
        return ["key", "--clearmodifiers", KEYS[action.key]]
    if isinstance(action, Drag):
        return drag_steps(action)
    match action:
        case Click():
            click = ["1"]
        case RightClick():
            click = ["3"]
        case DoubleClick():
            click = ["--repeat", "2", "--delay", "80", "1"]
        case Scroll():
            button = "4" if action.steps < 0 else "5"
            click = ["--repeat", str(abs(action.steps)), "--delay", "30", button]
    return ["mousemove", str(action.x), str(action.y), "click", *click]


class RunInside(Protocol):
    """Run a program where the desktop is and return what it printed."""

    async def __call__(
        self, container: str, /, *args: str, data: bytes = b"", timeout: float
    ) -> bytes: ...


async def docker_exec(
    container: str, *args: str, data: bytes = b"", timeout: float
) -> bytes:
    options = ["-i"] if data else []
    return await command(
        "exec", *options, container, *args, data=data or None, timeout=timeout
    )


class Executor:
    """Only this action surface is passed to a scripted driver."""

    def __init__(
        self,
        container: str,
        attempt_id: str,
        artifacts: Path,
        *,
        operation_timeout: float = 5,
        run_inside: RunInside = docker_exec,
    ) -> None:
        if not math.isfinite(operation_timeout) or operation_timeout <= 0:
            raise ValueError("invalid operation timeout")
        self.container, self.attempt_id, self.artifacts = (
            container,
            attempt_id,
            artifacts,
        )
        self.timeout = operation_timeout
        self.run_inside = run_inside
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
        return await self.run_inside(
            self.container, *args, data=data or b"", timeout=self.timeout
        )

    async def capture(self, *, role: ObservationRole = "step") -> str:
        """Screenshot the running desktop.

        Every observation is live: a paused desktop cannot be screenshotted, so no
        image is synchronized with the frozen file state that is graded.
        """
        raw = await self.guest(
            "/usr/bin/python3", "/opt/desktop/guest.py", "screenshot"
        )
        check_png(raw)  # Exactly the expected size: never scaled or cropped.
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
                    if isinstance(action, Wait):
                        await asyncio.sleep(action.ms / 1000)
                    elif isinstance(action, Type):
                        await self.guest(
                            "/usr/bin/python3",
                            "/opt/desktop/guest.py",
                            "type",
                            data=action.text.encode("utf-8"),
                        )
                    else:
                        await self.guest("xdotool", *input_args(action))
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
