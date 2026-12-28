"""Naming a group conversation."""

import unicodedata

from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from chatter.channel_events import add_metadata_event
from chatter.models import Channel, Member, User
from chatter.wire import ApiError


async def locked_group(
    session: AsyncSession,
    user: User,
    channel_id: str,
    name: str,
    expected_name: str | None,
    only_if_empty: bool = False,
) -> tuple[Channel, str]:
    if not channel_id or "\0" in channel_id:
        raise ApiError("invalid_arguments")
    channel = (
        await session.exec(
            select(Channel).where(Channel.id == channel_id).with_for_update()
        )
    ).first()
    member = await session.get(Member, (channel_id, user.id))
    if channel is None or member is None:
        raise ApiError("channel_not_found")
    if channel.kind != "mpim":
        raise ApiError("invalid_channel_type")
    if len(name.strip()) > 80 or any(
        unicodedata.category(c) in {"Cc", "Cs"} for c in name
    ):
        raise ApiError("invalid_name")
    name = name.strip()
    if channel.is_archived:
        raise ApiError("is_archived")
    if expected_name is not None and channel.group_display_name != expected_name:
        raise ApiError("name_changed")
    if only_if_empty and channel.group_display_name:
        raise ApiError("name_already_set")
    return channel, name


async def update_group_name(
    session: AsyncSession, user: User, channel: Channel, name: str
) -> None:
    old = channel.group_display_name
    if old != name:
        await add_metadata_event(session, channel, user, "group_name", old, name)
        channel.group_display_name = name
        session.add(channel)
