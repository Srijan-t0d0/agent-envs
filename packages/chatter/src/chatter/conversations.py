"""Channel visibility and keyset-paged conversation reads."""

import base64
import binascii
import re
from typing import Any

from psycopg.errors import UniqueViolation
from sqlalchemy import delete, func
from sqlalchemy.exc import IntegrityError
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from chatter.arguments import page_cursor, page_limit, require, validate_text
from chatter.models import Channel, Emoji, Member, Message, Reaction, User, WorldMeta
from chatter.wire import ApiError, decode_cursor, encode_cursor, make_ts, ts_key


def channel_cursor(channel_id: str) -> str:
    return base64.urlsafe_b64encode(f"channel:{channel_id}".encode()).decode("ascii")


def read_channel_cursor(cursor: str) -> str:
    try:
        if re.fullmatch(r"[A-Za-z0-9_-]+={0,2}", cursor) is None:
            raise ValueError("Invalid base64")
        decoded = base64.b64decode(cursor, altchars=b"-_", validate=True).decode()
        kind, channel_id = decoded.split(":", 1)
        if kind != "channel" or not channel_id:
            raise ValueError("Invalid channel cursor")
        validate_text(channel_id, "invalid_cursor")
        return channel_id
    except (ValueError, binascii.Error) as exc:
        raise ApiError("invalid_cursor") from exc


async def conversations_list(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    limit = page_limit(args)
    types = args.get("types", "public_channel")
    if not isinstance(types, str) or not set(types.split(",")) <= {
        "public_channel",
        "private_channel",
    }:
        raise ApiError("invalid_types")
    exclude = args.get("exclude_archived", False)
    if not isinstance(exclude, (str, bool)):
        raise ApiError("invalid_arguments")
    membership = select(Member.channel_id).where(Member.user_id == user.id)
    query = select(Channel).where(
        (~col(Channel.is_private)) | col(Channel.id).in_(membership)
    )
    kinds = types.split(",")
    if "public_channel" not in kinds:
        query = query.where(col(Channel.is_private))
    if "private_channel" not in kinds:
        query = query.where(~col(Channel.is_private))
    cursor = page_cursor(args)
    if cursor:
        channel_id = read_channel_cursor(cursor)
        if (await session.exec(query.where(Channel.id == channel_id))).first() is None:
            raise ApiError("invalid_cursor")
        query = query.where(Channel.id >= channel_id)
    rows = list((await session.exec(query.order_by(Channel.id).limit(limit + 1))).all())
    next_cursor = channel_cursor(rows[limit].id) if len(rows) > limit else ""
    page_ids = [channel.id for channel in rows[:limit]]
    counts = dict(
        (
            await session.exec(
                select(Member.channel_id, func.count())
                .where(col(Member.channel_id).in_(page_ids))
                .group_by(Member.channel_id)
            )
        ).all()
    )
    joined = set(
        (
            await session.exec(membership.where(col(Member.channel_id).in_(page_ids)))
        ).all()
    )
    channels = []
    for channel in rows[:limit]:
        # Archive filtering follows virtual paging, including short/empty pages.
        if exclude in (True, "true") and channel.is_archived:
            continue
        channels.append(
            {
                "id": channel.id,
                "name": channel.name,
                "is_channel": True,
                "is_private": channel.is_private,
                "is_archived": channel.is_archived,
                "is_member": channel.id in joined,
                "num_members": counts.get(channel.id, 0),
            }
        )
    return {"channels": channels, "response_metadata": {"next_cursor": next_cursor}}


async def conversations_history(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    channel = await require_channel(session, user, args, "not_in_channel")
    channel_id = channel.id
    limit = page_limit(args)
    query = select(Message).where(
        Message.channel_id == channel_id, col(Message.thread_ts).is_(None)
    )
    cursor = page_cursor(args)
    if cursor:
        seconds, micros = ts_key(decode_cursor(cursor))
        timestamp = seconds * 1_000_000 + micros
        if timestamp > 2**63 - 1:
            raise ApiError("invalid_cursor")
        if (await session.exec(query.where(Message.ts == timestamp))).first() is None:
            raise ApiError("invalid_cursor")
        query = query.where(Message.ts <= timestamp)
    rows = list(
        (
            await session.exec(query.order_by(col(Message.ts).desc()).limit(limit + 1))
        ).all()
    )
    has_more = len(rows) > limit
    next_cursor = encode_cursor(make_ts(rows[limit].ts, None)) if has_more else ""
    return {
        "messages": await message_objects(session, channel_id, rows[:limit]),
        "has_more": has_more,
        "response_metadata": {"next_cursor": next_cursor},
    }


async def message_objects(
    session: AsyncSession, channel_id: str, rows: list[Message]
) -> list[dict[str, Any]]:
    page_ts = [row.ts for row in rows]
    reply_counts = dict(
        (
            await session.exec(
                select(Message.thread_ts, func.count())
                .where(
                    Message.channel_id == channel_id,
                    col(Message.thread_ts).in_(page_ts),
                )
                .group_by(col(Message.thread_ts))
            )
        ).all()
    )
    reactions = (
        await session.exec(
            select(Reaction)
            .where(
                Reaction.channel_id == channel_id, col(Reaction.message_ts).in_(page_ts)
            )
            .order_by(col(Reaction.id))
        )
    ).all()
    grouped: dict[int, dict[str, list[str]]] = {}
    for reaction in reactions:
        grouped.setdefault(reaction.message_ts, {}).setdefault(
            reaction.name, []
        ).append(reaction.user_id)
    messages = []
    for row in rows:
        message: dict[str, Any] = {
            "type": "message",
            "user": row.user_id,
            "text": row.text,
            "ts": make_ts(row.ts, None),
        }
        replies = reply_counts.get(row.ts, 0)
        if row.thread_ts is not None:
            message["thread_ts"] = make_ts(row.thread_ts, None)
        elif replies:
            message.update(thread_ts=message["ts"], reply_count=replies)
        if row.ts in grouped:
            message["reactions"] = [
                {"name": name, "users": users, "count": len(users)}
                for name, users in grouped[row.ts].items()
            ]
        messages.append(message)
    return messages


async def require_channel(
    session: AsyncSession,
    user: User,
    args: dict[str, Any],
    membership_error: str,
    *,
    lock: bool = False,
) -> Channel:
    channel_id = require(args, "channel")
    if not isinstance(channel_id, str):
        raise ApiError("invalid_arguments")
    validate_text(channel_id, "invalid_arguments")
    query = select(Channel).where(Channel.id == channel_id)
    if lock:
        query = query.with_for_update()
    channel = (await session.exec(query)).first()
    member = await session.get(Member, (channel_id, user.id))
    if channel is None or (channel.is_private and member is None):
        raise ApiError("channel_not_found")
    if member is None:
        raise ApiError(membership_error)
    return channel


def timestamp_value(value: Any, error: str) -> int:
    if not isinstance(value, str):
        raise ApiError(error)
    try:
        seconds, micros = ts_key(value)
        timestamp = seconds * 1_000_000 + micros
        if timestamp > 2**63 - 1:
            raise ValueError("Timestamp out of range")
        return timestamp
    except ValueError as exc:
        raise ApiError(error) from exc


async def chat_post_message(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    channel = await require_channel(session, user, args, "not_in_channel", lock=True)
    if channel.is_archived:
        raise ApiError("is_archived")
    body = args.get("text")
    if body is None or body == "":
        raise ApiError("no_text")
    if not isinstance(body, str):
        raise ApiError("invalid_arguments")
    validate_text(body, "invalid_arguments")
    parent_ts = None
    if "thread_ts" in args:
        target_ts = timestamp_value(args["thread_ts"], "invalid_arguments")
        target = await session.get(Message, (channel.id, target_ts))
        if target is None:
            raise ApiError("invalid_arguments")
        parent_ts = target.thread_ts if target.thread_ts is not None else target.ts
    clock = await session.get(WorldMeta, "clock_us")
    assert clock is not None
    last = (
        await session.exec(
            select(Message.ts)
            .where(Message.channel_id == channel.id)
            .order_by(col(Message.ts).desc())
            .limit(1)
        )
    ).first()
    ts = make_ts(int(clock.value), make_ts(last, None) if last is not None else None)
    message = Message(
        channel_id=channel.id,
        ts=timestamp_value(ts, "invalid_arguments"),
        user_id=user.id,
        text=body,
        thread_ts=parent_ts,
    )
    session.add(message)
    await session.commit()
    return {
        "channel": channel.id,
        "ts": ts,
        "message": (await message_objects(session, channel.id, [message]))[0],
    }


async def conversations_replies(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    channel = await require_channel(session, user, args, "no_permission")
    timestamp = timestamp_value(require(args, "ts"), "thread_not_found")
    target = await session.get(Message, (channel.id, timestamp))
    if target is None:
        raise ApiError("thread_not_found")
    parent_ts = target.thread_ts if target.thread_ts is not None else target.ts
    query = select(Message).where(
        Message.channel_id == channel.id,
        (Message.ts == parent_ts) | (Message.thread_ts == parent_ts),
    )
    cursor = page_cursor(args)
    if cursor:
        next_ts = timestamp_value(decode_cursor(cursor), "invalid_cursor")
        if (
            await session.exec(
                query.where(Message.ts == next_ts, Message.thread_ts == parent_ts)
            )
        ).first() is None:
            raise ApiError("invalid_cursor")
        query = query.where(Message.ts >= next_ts, Message.ts != parent_ts)
    limit = page_limit({"limit": args.get("limit", 1000)})
    rows = list(
        (
            await session.exec(
                query.order_by(col(Message.ts) != parent_ts, col(Message.ts)).limit(
                    limit + 1
                )
            )
        ).all()
    )
    has_more = len(rows) > limit
    messages = await message_objects(session, channel.id, rows[:limit])
    for message in messages:
        message["thread_ts"] = make_ts(parent_ts, None)
    return {
        "messages": messages,
        "has_more": has_more,
        "response_metadata": {
            "next_cursor": encode_cursor(make_ts(rows[limit].ts, None))
            if has_more
            else ""
        },
    }


async def reactions_remove(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    if "file" in args or "file_comment" in args:
        raise ApiError("invalid_arguments")
    if any(
        args.get(key) is None or args.get(key) == "" for key in ("channel", "timestamp")
    ):
        raise ApiError("no_item_specified")
    channel = await require_channel(session, user, args, "no_permission")
    timestamp = timestamp_value(args["timestamp"], "bad_timestamp")
    if await session.get(Message, (channel.id, timestamp)) is None:
        raise ApiError("message_not_found")
    name = require(args, "name")
    if not isinstance(name, str):
        raise ApiError("invalid_name")
    validate_text(name, "invalid_name")
    if await session.get(Emoji, name) is None:
        raise ApiError("invalid_name")
    result = await session.execute(  # ty: ignore[deprecated]
        delete(Reaction)
        .where(
            col(Reaction.channel_id) == channel.id,
            col(Reaction.message_ts) == timestamp,
            col(Reaction.name) == name,
            col(Reaction.user_id) == user.id,
        )
        .returning(col(Reaction.id))
    )
    if result.scalar_one_or_none() is None:
        raise ApiError("no_reaction")
    await session.commit()
    return {}


async def reactions_add(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    channel = await require_channel(session, user, args, "no_permission")
    if channel.is_archived:
        raise ApiError("is_archived")
    timestamp = timestamp_value(require(args, "timestamp"), "bad_timestamp")
    if await session.get(Message, (channel.id, timestamp)) is None:
        raise ApiError("message_not_found")
    name = require(args, "name")
    if not isinstance(name, str):
        raise ApiError("invalid_name")
    validate_text(name, "invalid_name")
    if await session.get(Emoji, name) is None:
        raise ApiError("invalid_name")
    session.add(
        Reaction(
            channel_id=channel.id, message_ts=timestamp, name=name, user_id=user.id
        )
    )
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        if (
            isinstance(exc.orig, UniqueViolation)
            and exc.orig.diag.constraint_name == "reaction_message_name_user_key"
        ):
            raise ApiError("already_reacted") from exc
        raise
    return {}
