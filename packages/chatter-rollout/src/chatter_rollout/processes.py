"""The processes one attempt starts, each in its own group so that all of it can be stopped."""

import asyncio
import os
import signal
import sys
from collections.abc import Coroutine
from typing import Any

from chatter_rollout.receipt import Receipt
from harness.docker_cli import read_capped

OUTPUT_LIMIT = 4 * 1024 * 1024


def environment() -> dict[str, str]:
    return {
        key: os.environ[key]
        for key in ("PATH", "HOME", "PYTHONPATH", "LANG")
        if key in os.environ
    }


def signal_group(pid: int, signum: int) -> bool:
    """Signal a process group; return whether anything alive received it."""
    try:
        os.killpg(pid, signum)
    except (ProcessLookupError, PermissionError):
        return False
    return True


def group_exists(pid: int) -> bool:
    try:
        os.killpg(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        # macOS says this while the group holds only dead, uncollected processes.
        return True
    return True


async def group_gone(pid: int) -> None:
    while group_exists(pid):
        await asyncio.sleep(0.02)


class OwnedProcess:
    def __init__(self, process: asyncio.subprocess.Process) -> None:
        self.process = process
        self.stopped = False

    async def stop(self) -> bool:
        """Stop the entire owned session, even when its initial process has exited."""
        if self.stopped:
            return False
        escalated = False
        signal_group(self.process.pid, signal.SIGTERM)
        try:
            async with asyncio.timeout(14):
                await self.process.wait()
        except TimeoutError:
            escalated = True
        # A driver/browser child may outlive a successfully exited parent.
        if signal_group(self.process.pid, signal.SIGKILL):
            escalated = True
        async with asyncio.timeout(2):
            await self.process.wait()
        async with asyncio.timeout(2):
            await group_gone(self.process.pid)
        self.stopped = True
        return escalated


async def uninterrupted[T](work: Coroutine[Any, Any, T]) -> tuple[T, bool]:
    """Finish work even if the caller is cancelled; say whether it was."""
    task = asyncio.create_task(work)
    cancelled = False
    while True:
        try:
            return await asyncio.shield(task), cancelled
        except asyncio.CancelledError:
            cancelled = True


async def spawn(*args: str, env: dict[str, str] | None = None) -> OwnedProcess:
    process, cancelled = await uninterrupted(
        asyncio.create_subprocess_exec(
            *args,
            env=env or environment(),
            start_new_session=True,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
    )
    owned = OwnedProcess(process)
    if cancelled:
        await uninterrupted(owned.stop())
        raise asyncio.CancelledError
    return owned


async def command(
    *args: str, env: dict[str, str] | None = None, timeout: float = 30
) -> bytes:
    owned = await spawn(*args, env=env)
    assert owned.process.stdout is not None
    try:
        async with asyncio.timeout(timeout):
            output = await read_capped(owned.process.stdout, OUTPUT_LIMIT)
            if await owned.process.wait() != 0:
                raise RuntimeError("Owned subprocess failed; diagnostics withheld")
            return output
    finally:
        await owned.stop()


class Processes:
    """This attempt's processes by role. Each is written down before it starts."""

    def __init__(self, receipt: Receipt) -> None:
        self.receipt = receipt
        self.by_role: dict[str, OwnedProcess] = {}

    async def start(
        self, role: str, module: str, *args: str, env: dict[str, str]
    ) -> OwnedProcess:
        record: dict[str, Any] = {"intent": True, "pid": None}
        self.receipt["processes"][role] = record
        self.receipt.save()
        # Recovery finds an orphan by its module and owner, so both are arguments.
        owned = await spawn(
            sys.executable,
            "-m",
            module,
            *args,
            "--owner",
            self.receipt["attempt_id"],
            env=env,
        )
        self.by_role[role] = owned
        record["pid"] = owned.process.pid
        started = await command("ps", "-p", str(owned.process.pid), "-o", "lstart=")
        record["start_time"] = started.decode().strip()
        self.receipt.save()
        return owned

    async def run(
        self, role: str, module: str, *args: str, env: dict[str, str], timeout: float
    ) -> bytes:
        """Run a short-lived process to its end and return what it printed."""
        owned = await self.start(role, module, *args, env=env)
        assert owned.process.stdout is not None
        try:
            async with asyncio.timeout(timeout):
                output = await read_capped(owned.process.stdout, OUTPUT_LIMIT)
                if await owned.process.wait() != 0:
                    raise RuntimeError(f"Owned {role} process failed")
                return output
        finally:
            await owned.stop()
            self.receipt["processes"][role]["stopped"] = True
            self.receipt.save()

    def exited(self, *roles: str) -> list[str]:
        return [
            role
            for role in roles
            if role in self.by_role
            and self.by_role[role].process.returncode is not None
        ]

    async def stop(self, *roles: str) -> None:
        for role in roles:
            if role in self.by_role:
                await self.by_role[role].stop()

    async def stop_all(self) -> None:
        """Try to stop every process, newest first, and record each failure."""
        for role, owned in reversed(list(self.by_role.items())):
            try:
                await owned.stop()
            except Exception as error:  # noqa: BLE001 - each process gets its own try
                self.receipt.add_cleanup_error(role, type(error).__name__)

    def all_stopped(self) -> bool:
        return all(owned.stopped for owned in self.by_role.values())
