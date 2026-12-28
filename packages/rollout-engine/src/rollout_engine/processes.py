"""The programs one attempt starts, each in its own group so that all of it can be stopped."""

import asyncio
import os
import signal
from collections.abc import Coroutine
from pathlib import Path
from typing import Any

from harness.docker_cli import read_capped
from rollout_engine.receipt import Receipt

OUTPUT_LIMIT = 4 * 1024 * 1024
# AWS_PROFILE only names a login in ~/.aws, which a cluster's kubeconfig needs. Variables
# that hold a key are left out: whoever needs one adds it for that program alone.
PASSED_ON = ("PATH", "HOME", "PYTHONPATH", "LANG", "AWS_PROFILE")


def environment() -> dict[str, str]:
    """What every program needs from this one."""
    return {key: os.environ[key] for key in PASSED_ON if key in os.environ}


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


async def spawn(
    *args: str, env: dict[str, str] | None = None, log: Path | None = None
) -> OwnedProcess:
    if log is not None:
        with log.open("ab") as stream:
            return await _spawn(args, env, stream, asyncio.subprocess.STDOUT)
    return await _spawn(args, env, asyncio.subprocess.PIPE, asyncio.subprocess.DEVNULL)


async def _spawn(
    args: tuple[str, ...], env: dict[str, str] | None, stdout: Any, stderr: Any
) -> OwnedProcess:
    process, cancelled = await uninterrupted(
        asyncio.create_subprocess_exec(
            *args,
            env=env or environment(),
            start_new_session=True,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=stdout,
            stderr=stderr,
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
    """This attempt's programs by role. Each is written down before it starts.

    What a program prints goes to logs/ROLE.txt in the attempt's folder.
    """

    def __init__(self, receipt: Receipt) -> None:
        self.receipt = receipt
        self.by_role: dict[str, OwnedProcess] = {}
        self.logs = receipt.path.parent / "logs"

    async def start(
        self, role: str, *args: str, env: dict[str, str] | None = None
    ) -> OwnedProcess:
        # After a crash, recovery recognises a program by the attempt id it was given.
        if not any(self.receipt["attempt_id"] in argument for argument in args):
            raise ValueError(f"{role} must be started with the attempt id")
        record: dict[str, Any] = {"intent": True, "pid": None}
        self.receipt["processes"][role] = record
        self.receipt.save()
        self.logs.mkdir(exist_ok=True)
        owned = await spawn(*args, env=env, log=self.logs / f"{role}.txt")
        self.by_role[role] = owned
        record["pid"] = owned.process.pid
        try:
            started = await command("ps", "-p", str(owned.process.pid), "-o", "lstart=")
            record["start_time"] = started.decode().strip()
        except RuntimeError:
            record["start_time"] = None  # it has already ended
        self.receipt.save()
        return owned

    async def run(
        self,
        role: str,
        *args: str,
        timeout: float,
        env: dict[str, str] | None = None,
        check: bool = True,
    ) -> None:
        """Run a program to its end. If it is interrupted, all of it is stopped."""
        owned = await self.start(role, *args, env=env)
        try:
            async with asyncio.timeout(timeout):
                code = await owned.process.wait()
        finally:
            await owned.stop()
            self.receipt["processes"][role]["stopped"] = True
            self.receipt.save()
        if check and code != 0:
            raise RuntimeError(f"{role} failed; see logs/{role}.txt")

    async def stop(self, role: str) -> None:
        if role in self.by_role:
            await self.by_role[role].stop()
            self.receipt["processes"][role]["stopped"] = True
