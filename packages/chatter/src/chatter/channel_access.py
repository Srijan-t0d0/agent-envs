"""Who may see, post in or manage a channel."""

from typing import Any

from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from chatter.arguments import require, validate_text
from chatter.models import Channel, Member, User
from chatter.wire import ApiError


async def visible_channel(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> Channel:
    channel_id = require(args, "channel")
    if not isinstance(channel_id, str):
        raise ApiError("invalid_arguments")
    validate_text(channel_id, "invalid_arguments")
    channel = await session.get(Channel, channel_id)
    if channel is None or (
        channel.is_private and await session.get(Member, (channel_id, user.id)) is None
    ):
        raise ApiError("channel_not_found")
    return channel


async def management_channel(
    session: AsyncSession, user: User, args: dict[str, Any], *, member: bool = True
) -> Channel:
    channel_id = require(args, "channel")
    if not isinstance(channel_id, str):
        raise ApiError("invalid_arguments")
    validate_text(channel_id, "invalid_arguments")
    channel = (
        await session.exec(
            select(Channel).where(Channel.id == channel_id).with_for_update()
        )
    ).first()
    joined = await session.get(Member, (channel_id, user.id))
    if channel is None or (channel.is_private and joined is None):
        raise ApiError("channel_not_found")
    if channel.kind != "channel":
        raise ApiError("method_not_supported_for_channel_type")
    if member and joined is None:
        raise ApiError("not_in_channel")
    return channel


async def can_read(session: AsyncSession, user: User, channel_id: str) -> bool:
    """Members read any conversation; humans also read public channels.

    Bots only see content in conversations they are members of.
    """
    channel = await session.get(Channel, channel_id)
    if channel is None:
        return False
    if await session.get(Member, (channel_id, user.id)) is not None:
        return True
    return channel.kind == "channel" and not channel.is_private and not user.is_bot


async def require_channel(
    session: AsyncSession,
    user: User,
    args: dict[str, Any],
    membership_error: str,
    *,
    lock: bool = False,
    public_ok: bool = False,
) -> Channel:
    channel_id = require(args, "channel")
    if not isinstance(channel_id, str):
        raise ApiError("invalid_arguments")
    validate_text(channel_id, "invalid_arguments")
    query = (
        select(Channel)
        .where(Channel.id == channel_id)
        .execution_options(populate_existing=True)
    )
    if lock:
        query = query.with_for_update()
    channel = (await session.exec(query)).first()
    member = await session.get(Member, (channel_id, user.id), populate_existing=True)
    if channel is None or (channel.is_private and member is None):
        raise ApiError("channel_not_found")
    # Slack lets workspace users (not bots) read a public channel's history.
    if member is None and not (
        public_ok and channel.kind == "channel" and not user.is_bot
    ):
        raise ApiError(membership_error)
    return channel
