"""Do a piece of work again and again while something else runs."""

import asyncio
import logging
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager, suppress

from rollout_engine.processes import uninterrupted

logger = logging.getLogger(__name__)


@asynccontextmanager
async def repeated(
    name: str, work: Callable[[], Awaitable[None]], *, wait_seconds: float
) -> AsyncGenerator[None]:
    """Repeat the work until the block ends, and then do it once more.

    A failure is logged and the work is tried again; it never reaches the block.
    """
    block_ended = asyncio.Event()

    async def repeat() -> None:
        last_failure = None
        while True:
            # Read before the work, so the last round sees all that the block did.
            is_last_round = block_ended.is_set()
            try:
                await work()
                last_failure = None
            except Exception as error:  # noqa: BLE001 - evidence must not end an attempt
                failure = type(error).__name__
                if failure != last_failure:
                    logger.warning("%s failed: %s", name, failure)
                last_failure = failure
            if is_last_round:
                return
            with suppress(TimeoutError):
                await asyncio.wait_for(block_ended.wait(), wait_seconds)

    repeating = asyncio.create_task(repeat())
    try:
        yield
    finally:
        block_ended.set()
        _, cancelled = await uninterrupted(asyncio.wait({repeating}))
        if cancelled:
            raise asyncio.CancelledError
