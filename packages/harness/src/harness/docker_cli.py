"""Run the trusted Docker and sandbox command lines, with bounded output and time."""

import asyncio
import re

from harness.errors import IsolationError, WorkerProtocolError

MAX_REPLY = 12 * 1024 * 1024  # Maximum reply bytes.
MAX_TEXT = 16 * 1024  # Maximum text bytes.


# Read process output within byte limits.
def image_id(value: str) -> str:
    """A tag can point to another image tomorrow; an ID cannot."""
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", value):
        raise ValueError("Use an immutable local image ID")
    return value


async def read_capped(stream: asyncio.StreamReader, cap: int) -> bytes:
    result = bytearray()  # Accumulated output bytes.
    # Read bounded chunks.
    while chunk := await stream.read(min(65536, cap + 1 - len(result))):
        result.extend(chunk)
        if len(result) > cap:
            raise WorkerProtocolError("output limit exceeded")
    return bytes(result)


async def run_capped(
    *args: str, timeout: float, cap: int = MAX_REPLY, problem: str
) -> bytes:
    """Bound both pipes and reap the trusted CLI, even on cancellation/overflow."""
    process = await asyncio.create_subprocess_exec(
        *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    assert process.stdout is not None and process.stderr is not None
    readers = [
        asyncio.create_task(read_capped(process.stdout, cap)),
        asyncio.create_task(read_capped(process.stderr, MAX_TEXT)),
    ]
    try:
        async with asyncio.timeout(timeout):
            output, _ = await asyncio.gather(*readers)
            if await process.wait() != 0:
                raise IsolationError(f"{problem}; diagnostics withheld")
            return output
    finally:
        for reader in readers:
            reader.cancel()
        await asyncio.gather(*readers, return_exceptions=True)
        async with asyncio.timeout(2):
            await kill(process)


async def kill(process: asyncio.subprocess.Process) -> None:
    if process.returncode is None:
        try:
            process.kill()
        except ProcessLookupError:
            pass
    await process.wait()


async def docker_command(
    *args: str, timeout: float = 10, cap: int = MAX_REPLY
) -> bytes:
    return await run_capped(
        "docker", *args, timeout=timeout, cap=cap, problem="Docker operation failed"
    )
