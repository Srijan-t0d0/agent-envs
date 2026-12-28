"""System messages that record joins, renames and other channel changes."""

from sqlalchemy import func
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from chatter.arguments import timestamp_value
from chatter.clock import world_us
from chatter.models import Channel, Ephemeral, Message, User
from chatter.wire import make_ts


async def next_message_ts(session: AsyncSession, channel_id: str) -> str:
    now = await world_us(session)
    await session.flush()
    last = (
        await session.exec(
            select(Message.ts)
            .where(Message.channel_id == channel_id)
            .order_by(col(Message.ts).desc())
            .limit(1)
        )
    ).first()
    # Ephemeral messages share the timeline, so their ts are never reused.
    ephemeral = (
        await session.exec(
            select(func.max(Ephemeral.ts)).where(Ephemeral.channel_id == channel_id)
        )
    ).first()
    if ephemeral is not None and (last is None or ephemeral > last):
        last = ephemeral
    return make_ts(now, make_ts(last, None) if last is not None else None)


MEMBERSHIP_EVENTS = {
    "channel_join": "has joined the channel",
    "channel_leave": "has left the channel",
    "channel_archive": "archived the channel",
    "channel_unarchive": "un-archived the channel",
}


async def add_channel_event(
    session: AsyncSession,
    channel: Channel,
    user_id: str,
    subtype: str,
    inviter: str | None = None,
) -> None:
    """Slack-style system message for join/leave/archive (no metadata values)."""
    if channel.kind != "channel":
        return
    ts = await next_message_ts(session, channel.id)
    session.add(
        Message(
            channel_id=channel.id,
            ts=timestamp_value(ts, "invalid_arguments"),
            user_id=user_id,
            text=f"<@{user_id}> {MEMBERSHIP_EVENTS[subtype]}",
            subtype=subtype,
            old_value=inviter,
        )
    )


async def add_metadata_event(
    session: AsyncSession,
    channel: Channel,
    user: User,
    subtype: str,
    old: str,
    new: str,
) -> None:
    ts = await next_message_ts(session, channel.id)
    kind, field = subtype.split("_", 1)
    if field == "name":
        text = f'<@{user.id}> changed the {kind} name from "{old}" to "{new}"'
    else:
        text = f"<@{user.id}> changed the {kind} {field}: {new}"
    session.add(
        Message(
            channel_id=channel.id,
            ts=timestamp_value(ts, "invalid_arguments"),
            user_id=user.id,
            text=text,
            subtype=subtype,
            old_value=old,
            new_value=new,
        )
    )
