"""Add and remove emoji reactions."""

from typing import Any

from psycopg.errors import UniqueViolation
from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError
from sqlmodel import col
from sqlmodel.ext.asyncio.session import AsyncSession

from chatter.arguments import require, timestamp_value, validate_text
from chatter.channel_access import require_channel
from chatter.models import Emoji, Message, Reaction, User
from chatter.wire import ApiError


async def reactions_remove(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    if "file" in args or "file_comment" in args:
        raise ApiError("invalid_arguments")
    if any(
        args.get(key) is None or args.get(key) == "" for key in ("channel", "timestamp")
    ):
        raise ApiError("no_item_specified")
    channel = await require_channel(session, user, args, "no_permission", lock=True)
    timestamp = timestamp_value(args["timestamp"], "bad_timestamp")
    target = await session.get(Message, (channel.id, timestamp))
    if target is None or target.deleted or target.subtype is not None:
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
    channel = await require_channel(session, user, args, "no_permission", lock=True)
    if channel.is_archived:
        raise ApiError("is_archived")
    timestamp = timestamp_value(require(args, "timestamp"), "bad_timestamp")
    target = await session.get(Message, (channel.id, timestamp))
    if target is None or target.deleted or target.subtype is not None:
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
