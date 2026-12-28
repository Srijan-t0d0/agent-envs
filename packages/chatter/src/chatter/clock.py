"""The world's clock: a stored value that moves only when a test or run advances it."""

from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from chatter.models import WorldMeta


async def world_us(session: AsyncSession) -> int:
    """World time in microseconds."""
    clock = await session.get(WorldMeta, "clock_us")
    assert clock is not None
    return int(clock.value)


async def world_seconds(session: AsyncSession) -> int:
    return await world_us(session) // 1_000_000


async def lock_clock(session: AsyncSession) -> WorldMeta:
    """Acquire first, before any channel, draft, or scheduled-row locks."""
    clock = (
        await session.exec(
            select(WorldMeta)
            .where(WorldMeta.key == "clock_us")
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).one()
    return clock
