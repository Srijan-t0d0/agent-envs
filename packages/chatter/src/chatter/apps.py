"""App, team and bot lookups, plus the Slack SDK's smaller methods."""

from typing import Any

from sqlalchemy import func
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from chatter.arguments import cursor_page, require, timestamp_value, validate_text
from chatter.channel_access import management_channel
from chatter.channel_events import next_message_ts
from chatter.clock import world_seconds
from chatter.conversations import conversations_list
from chatter.links import permalink
from chatter.message_view import bot_object, message_objects
from chatter.messages import validate_post_message
from chatter.models import (
    Bot,
    Channel,
    Emoji,
    Ephemeral,
    Member,
    Message,
    Reaction,
    User,
    WorldMeta,
)
from chatter.standard_emoji import STANDARD_EMOJI
from chatter.users import user_object
from chatter.wire import ApiError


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


async def readable_channel(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> str:
    channel_id = require(args, "channel")
    if not isinstance(channel_id, str):
        raise ApiError("invalid_arguments")
    validate_text(channel_id, "invalid_arguments")
    if not await can_read(session, user, channel_id):
        raise ApiError("channel_not_found")
    return channel_id


async def team_object(session: AsyncSession) -> dict[str, Any]:
    meta = {
        key: row.value
        for key in ("team_id", "team", "url")
        if (row := await session.get(WorldMeta, key)) is not None
    }
    return {
        "id": meta["team_id"],
        "name": meta["team"],
        "domain": meta["team"].lower(),
        "email_domain": "chatter.test",
        "url": meta["url"],
        "icon": {"image_default": True},
    }


async def team_info(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    return {"team": await team_object(session)}


async def bots_info(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    bot_id = args.get("bot")
    if bot_id in (None, ""):
        bot = (await session.exec(select(Bot).where(Bot.user_id == user.id))).first()
    elif isinstance(bot_id, str):
        validate_text(bot_id, "invalid_arguments")
        bot = await session.get(Bot, bot_id)
    else:
        raise ApiError("invalid_arguments")
    if bot is None:
        raise ApiError("bot_not_found")
    team = await session.get(WorldMeta, "team_id")
    return {"bot": bot_object(bot, team.value if team else "")}


async def users_lookup_by_email(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    email = require(args, "email")
    if not isinstance(email, str):
        raise ApiError("invalid_arguments")
    validate_text(email, "invalid_arguments")
    target = (
        await session.exec(
            select(User).where(
                func.lower(User.email) == email.strip().lower(),
                User.email != "",
                ~col(User.deleted),
            )
        )
    ).first()
    if target is None:
        raise ApiError("users_not_found")
    team = await session.get(WorldMeta, "team_id")
    assert team is not None
    return {"user": user_object(target, team.value)}


async def users_conversations(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    target = args.get("user") or user.id
    if not isinstance(target, str):
        raise ApiError("invalid_arguments")
    validate_text(target, "invalid_arguments")
    if await session.get(User, target) is None:
        raise ApiError("user_not_found")
    return await conversations_list(session, user, args, member_of=target)


async def conversations_kick(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    channel = await management_channel(session, user, args)
    target = require(args, "user")
    if not isinstance(target, str):
        raise ApiError("invalid_arguments")
    validate_text(target, "invalid_arguments")
    if await session.get(User, target) is None:
        raise ApiError("user_not_found")
    if target == user.id:
        raise ApiError("cant_kick_self")
    if channel.id == "C0000GEN":
        raise ApiError("cant_kick_from_general")
    if channel.is_archived:
        raise ApiError("is_archived")
    member = await session.get(Member, (channel.id, target))
    if member is None:
        raise ApiError("not_in_channel")
    await session.delete(member)
    await session.commit()
    return {}


async def chat_get_permalink(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    channel_id = await readable_channel(session, user, args)
    ts = timestamp_value(require(args, "message_ts"), "message_not_found")
    row = await session.get(Message, (channel_id, ts))
    if row is None or row.deleted:
        raise ApiError("message_not_found")
    return {
        "channel": channel_id,
        "permalink": await permalink(session, channel_id, ts),
    }


async def chat_post_ephemeral(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    target = require(args, "user")
    if not isinstance(target, str):
        raise ApiError("invalid_arguments")
    validate_text(target, "invalid_arguments")
    fields = {key: value for key, value in args.items() if key != "user"}
    channel, body, blocks, parent_ts = await validate_post_message(
        session, user, fields
    )
    recipient = await session.get(User, target)
    if recipient is None or recipient.deleted:
        raise ApiError("user_not_found")
    if await session.get(Member, (channel.id, target)) is None:
        raise ApiError("user_not_in_channel")
    ts = await next_message_ts(session, channel.id)
    session.add(
        Ephemeral(
            channel_id=channel.id,
            ts=timestamp_value(ts, "invalid_arguments"),
            thread_ts=parent_ts,
            author_id=user.id,
            user_id=target,
            text=body,
            blocks=blocks,
        )
    )
    await session.commit()
    return {"message_ts": ts}


async def reactions_get(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    if "file" in args or "file_comment" in args:
        raise ApiError("invalid_arguments")
    if not args.get("channel") or not args.get("timestamp"):
        raise ApiError("no_item_specified")
    channel_id = await readable_channel(session, user, args)
    ts = timestamp_value(args["timestamp"], "bad_timestamp")
    row = await session.get(Message, (channel_id, ts))
    if row is None or row.deleted:
        raise ApiError("message_not_found")
    message = (await message_objects(session, channel_id, [row]))[0]
    message["permalink"] = await permalink(session, channel_id, ts)
    return {"type": "message", "channel": channel_id, "message": message}


async def reactions_list(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    target = args.get("user") or user.id
    if not isinstance(target, str):
        raise ApiError("invalid_arguments")
    validate_text(target, "invalid_arguments")
    if await session.get(User, target) is None:
        raise ApiError("user_not_found")
    rows = (
        await session.exec(
            select(Reaction.channel_id, Reaction.message_ts, func.max(Reaction.id))
            .join(
                Message,
                (col(Message.channel_id) == col(Reaction.channel_id))
                & (col(Message.ts) == col(Reaction.message_ts)),
            )
            .where(Reaction.user_id == target, ~col(Message.deleted))
            .group_by(col(Reaction.channel_id), col(Reaction.message_ts))
            .order_by(func.max(Reaction.id).desc())
        )
    ).all()
    visible = [
        (channel_id, ts)
        for channel_id, ts, _ in rows
        if await can_read(session, user, channel_id)
    ]
    page, next_cursor = cursor_page(visible, args)
    items = []
    for channel_id, ts in page:
        row = await session.get(Message, (channel_id, ts))
        assert row is not None
        message = (await message_objects(session, channel_id, [row]))[0]
        message["permalink"] = await permalink(session, channel_id, ts)
        items.append({"type": "message", "channel": channel_id, "message": message})
    return {"items": items, "response_metadata": {"next_cursor": next_cursor}}


_STANDARD = frozenset(STANDARD_EMOJI)


async def emoji_list(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    """Slack's emoji.list: the workspace's custom emoji, name -> image URL.

    The world's emoji registry holds Slack's standard set plus any custom names;
    like Slack, only the custom ones are listed (standard emoji are built in).
    """
    team = await team_object(session)
    now = await world_seconds(session)
    names = sorted(
        name
        for name in (await session.exec(select(Emoji.name))).all()
        if name not in _STANDARD
    )
    base = team["url"].rstrip("/")
    return {
        "emoji": {name: f"{base}/emoji/{name}.png" for name in names},
        "cache_ts": f"{now}.000000",
    }


METHODS = {
    "emoji.list": emoji_list,
    "bots.info": bots_info,
    "team.info": team_info,
    "users.lookupByEmail": users_lookup_by_email,
    "users.conversations": users_conversations,
    "conversations.kick": conversations_kick,
    "chat.getPermalink": chat_get_permalink,
    "chat.postEphemeral": chat_post_ephemeral,
    "reactions.get": reactions_get,
    "reactions.list": reactions_list,
}
