"""List, describe and open conversations."""

import uuid
from typing import Any

from sqlalchemy import func, or_
from sqlalchemy.sql import ColumnElement
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from chatter.arguments import boolean_argument, page_cursor, page_limit, validate_text
from chatter.channel_access import require_channel, visible_channel
from chatter.clock import world_seconds
from chatter.models import Channel, Member, User, WorldMeta
from chatter.unreads import read_states
from chatter.wire import ApiError, cursor_from, cursor_text


def channel_metadata(channel: Channel) -> dict[str, Any]:
    return {
        key: {
            "value": getattr(channel, key),
            "creator": getattr(channel, f"{key}_creator"),
            "last_set": getattr(channel, f"{key}_last_set"),
        }
        for key in ("topic", "purpose")
    }


def channel_cursor(channel_id: str) -> str:
    return cursor_from(f"channel:{channel_id}")


def read_channel_cursor(cursor: str) -> str:
    try:
        decoded = cursor_text(cursor)
        kind, channel_id = decoded.split(":", 1)
        if kind != "channel" or not channel_id:
            raise ValueError("Invalid channel cursor")
        validate_text(channel_id, "invalid_cursor")
        return channel_id
    except ValueError as exc:
        raise ApiError("invalid_cursor") from exc


async def conversations_list(
    session: AsyncSession,
    user: User,
    args: dict[str, Any],
    *,
    member_of: str | None = None,
) -> dict[str, Any]:
    limit = page_limit(args)
    types = args.get("types", "public_channel")
    if not isinstance(types, str) or not set(types.split(",")) <= {
        "public_channel",
        "private_channel",
        "im",
        "mpim",
    }:
        raise ApiError("invalid_types")
    exclude = args.get("exclude_archived", False)
    if not isinstance(exclude, (str, bool)):
        raise ApiError("invalid_arguments")
    membership = select(Member.channel_id).where(Member.user_id == user.id)
    query = select(Channel).where(
        (~col(Channel.is_private)) | col(Channel.id).in_(membership)
    )
    if member_of is not None:
        query = query.where(
            col(Channel.id).in_(
                select(Member.channel_id).where(Member.user_id == member_of)
            )
        )
    kinds = types.split(",")
    filters: list[ColumnElement[bool]] = []
    if "public_channel" in kinds:
        filters.append((col(Channel.kind) == "channel") & (~col(Channel.is_private)))
    if "private_channel" in kinds:
        filters.append((col(Channel.kind) == "channel") & col(Channel.is_private))
    if "im" in kinds:
        filters.append(col(Channel.kind) == "im")
    if "mpim" in kinds:
        filters.append(col(Channel.kind) == "mpim")
    query = query.where(or_(False, *filters))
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
    dm_ids = [channel.id for channel in rows[:limit] if channel.kind != "channel"]
    dm_members: dict[str, list[str]] = {}
    for channel_id, member_id in (
        await session.exec(
            select(Member.channel_id, Member.user_id)
            .where(col(Member.channel_id).in_(dm_ids))
            .order_by(Member.user_id)
        )
    ).all():
        dm_members.setdefault(channel_id, []).append(member_id)
    team = await session.get(WorldMeta, "team_id")
    assert team is not None
    channels = []
    for channel in rows[:limit]:
        # Archive filtering follows virtual paging, including short/empty pages.
        if exclude in (True, "true") and channel.is_archived:
            continue
        item = {
            "id": channel.id,
            "name": channel.name,
            "name_normalized": channel.name,
            "context_team_id": team.value,
            "created": channel.created,
            "creator": channel.creator,
            "is_channel": channel.kind != "im",
            "is_im": channel.kind == "im",
            "is_mpim": channel.kind == "mpim",
            "is_private": channel.is_private,
            "is_archived": channel.is_archived,
            "is_member": channel.id in joined,
            "num_members": counts.get(channel.id, 0),
        }
        if channel.kind in ("channel", "mpim"):
            item.update(channel_metadata(channel))
        if channel.kind != "channel":
            members = dm_members[channel.id]
            item.update(members=members, group_display_name=channel.group_display_name)
            if channel.kind == "im":
                item["user"] = next((uid for uid in members if uid != user.id), user.id)
        channels.append(item)
    return {"channels": channels, "response_metadata": {"next_cursor": next_cursor}}


async def conversations_info(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    channel = await visible_channel(session, user, args)
    member = await session.get(Member, (channel.id, user.id))
    team = await session.get(WorldMeta, "team_id")
    assert team is not None
    result: dict[str, Any] = {
        "id": channel.id,
        "name": channel.name,
        "name_normalized": channel.name,
        "context_team_id": team.value,
        "created": channel.created,
        "creator": channel.creator,
        "is_channel": channel.kind != "im",
        "is_im": channel.kind == "im",
        "is_mpim": channel.kind == "mpim",
        "is_private": channel.is_private,
        "is_archived": channel.is_archived,
        "is_member": member is not None,
    }
    if channel.kind in ("channel", "mpim"):
        result.update(channel_metadata(channel))
    if channel.kind != "channel":
        result["group_display_name"] = channel.group_display_name
    if boolean_argument(args, "include_locale"):
        result["locale"] = channel.locale
    if args.get("include_num_members") in (True, "true", "1"):
        result["num_members"] = (
            await session.exec(
                select(func.count())
                .select_from(Member)
                .where(Member.channel_id == channel.id)
            )
        ).one()
    if channel.kind != "channel":
        ids = list(
            (
                await session.exec(
                    select(Member.user_id)
                    .where(Member.channel_id == channel.id)
                    .order_by(Member.user_id)
                )
            ).all()
        )
        result["members"] = ids
        if channel.kind == "im":
            result["user"] = next((uid for uid in ids if uid != user.id), user.id)
    if member is not None:
        state = (await read_states(session, user, channel.id))[channel.id]
        result["last_read"] = state["last_read"]
        result["unread_count"] = state["unread_count"]
        result["unread_count_display"] = state["unread_count"]
    return {"channel": result}


async def conversations_members(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    channel = await visible_channel(session, user, args)
    limit = page_limit(args)
    cursor = page_cursor(args)
    query = select(Member.user_id).where(Member.channel_id == channel.id)
    if cursor:
        try:
            decoded = cursor_text(cursor)
            kind, cursor_channel, uid = decoded.split(":", 2)
            if kind != "member" or cursor_channel != channel.id or not uid:
                raise ValueError("Invalid cursor")
            validate_text(uid, "invalid_cursor")
        except ValueError as exc:
            raise ApiError("invalid_cursor") from exc
        if await session.get(Member, (channel.id, uid)) is None:
            raise ApiError("invalid_cursor")
        query = query.where(Member.user_id >= uid)
    rows = list(
        (await session.exec(query.order_by(Member.user_id).limit(limit + 1))).all()
    )
    next_cursor = (
        cursor_from(f"member:{channel.id}:{rows[limit]}") if len(rows) > limit else ""
    )
    return {"members": rows[:limit], "response_metadata": {"next_cursor": next_cursor}}


async def conversations_open(
    session: AsyncSession, user: User, args: dict[str, Any], *, commit: bool = True
) -> dict[str, Any]:
    channel_id = args.get("channel")
    users = args.get("users")
    ids: list[str] = []
    return_im = boolean_argument(args, "return_im")
    prevent_creation = boolean_argument(args, "prevent_creation")
    if channel_id and users:
        raise ApiError("invalid_arguments")
    if channel_id:
        channel = await require_channel(session, user, args, "channel_not_found")
        if channel.kind == "channel":
            raise ApiError("method_not_supported_for_channel_type")
        existing = True
    else:
        if not isinstance(users, str) or not users:
            raise ApiError("users_list_not_supplied")
        ids = str(users).split(",")
        if any(not item or "\0" in item for item in ids) or len(set(ids)) != len(ids):
            raise ApiError("invalid_arguments")
        if len(ids) > 8:
            raise ApiError("too_many_users")
        for uid in ids:
            validate_text(uid, "invalid_arguments")
            recipient = await session.get(User, uid)
            if recipient is None:
                raise ApiError("user_not_found")
            if recipient.deleted:
                raise ApiError("user_disabled")
        members = sorted(set(ids) | {user.id})
        key = ",".join(members)
        await session.exec(
            select(func.pg_advisory_xact_lock(func.hashtextextended(key, 0)))
        )
        found = (
            await session.exec(select(Channel).where(Channel.dm_key == key))
        ).first()
        existing = found is not None
        if found is None:
            if prevent_creation:
                raise ApiError("channel_not_found")
            kind = "im" if len(members) <= 2 else "mpim"
            now = await world_seconds(session)
            channel = Channel(
                id=("D" if kind == "im" else "G") + uuid.uuid4().hex.upper(),
                name="",
                is_private=True,
                created=now,
                creator=user.id,
                kind=kind,
                dm_key=key,
            )
            session.add(channel)
            await session.flush()
            for uid in members:
                session.add(Member(channel_id=channel.id, user_id=uid))
            if commit:
                await session.commit()
            else:
                await session.flush()
        else:
            channel = found
    result: dict[str, Any] = {"channel": {"id": channel.id}}
    if existing:
        result.update(no_op=True, already_open=True)
    if return_im:
        result["channel"] = (
            await conversations_info(session, user, {"channel": channel.id})
        )["channel"]
        if channel.kind == "mpim" and not channel_id:
            result["channel"]["members"] = ids + (
                [user.id] if user.id not in ids else []
            )
    return result
