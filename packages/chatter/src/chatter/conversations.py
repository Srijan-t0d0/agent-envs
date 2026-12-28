"""Channel visibility and keyset-paged conversation reads."""

import base64
import binascii
import copy
import re
import uuid
from typing import Any

from psycopg.errors import UniqueViolation
from sqlalchemy import delete, func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.sql import ColumnElement
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from chatter.arguments import (
    include_locale,
    page_cursor,
    page_limit,
    require,
    validate_text,
)
from chatter.forwarding import (
    message_link_projection,
    snapshot_projection,
    sync_existing_link_body,
)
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
from chatter.rich_text import fallback, validate_blocks
from chatter.wire import ApiError, decode_cursor, encode_cursor, make_ts, ts_key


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
    if include_locale(args):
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
        from chatter.unreads import read_states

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
            if re.fullmatch(r"[A-Za-z0-9_-]+={0,2}", cursor) is None:
                raise ValueError("Invalid cursor")
            decoded = base64.b64decode(cursor, altchars=b"-_", validate=True).decode()
            kind, cursor_channel, uid = decoded.split(":", 2)
            if kind != "member" or cursor_channel != channel.id or not uid:
                raise ValueError("Invalid cursor")
            validate_text(uid, "invalid_cursor")
        except (ValueError, binascii.Error) as exc:
            raise ApiError("invalid_cursor") from exc
        if await session.get(Member, (channel.id, uid)) is None:
            raise ApiError("invalid_cursor")
        query = query.where(Member.user_id >= uid)
    rows = list(
        (await session.exec(query.order_by(Member.user_id).limit(limit + 1))).all()
    )
    next_cursor = (
        base64.urlsafe_b64encode(f"member:{channel.id}:{rows[limit]}".encode()).decode(
            "ascii"
        )
        if len(rows) > limit
        else ""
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
            clock = await session.get(WorldMeta, "clock_us")
            assert clock is not None
            channel = Channel(
                id=("D" if kind == "im" else "G") + uuid.uuid4().hex.upper(),
                name="",
                is_private=True,
                created=int(clock.value) // 1_000_000,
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


def channel_name(args: dict[str, Any]) -> str:
    name = require(args, "name")
    if not isinstance(name, str):
        raise ApiError("invalid_name")
    validate_text(name, "invalid_name")
    if len(name) > 80:
        raise ApiError("invalid_name_maxlength")
    if not re.fullmatch(r"[a-z0-9_-]+", name):
        raise ApiError("invalid_name_specials")
    if not re.search(r"[a-z0-9]", name):
        raise ApiError("invalid_name_punctuation")
    return name


def boolean_argument(args: dict[str, Any], key: str) -> bool:
    value = args.get(key, False)
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value in ("true", "false", "1", "0"):
        return value in ("true", "1")
    raise ApiError("invalid_arguments")


async def lock_names(session: AsyncSession) -> None:
    await session.exec(select(func.pg_advisory_xact_lock(4850181442196226381)))


async def ensure_name_available(
    session: AsyncSession, name: str, channel_id: str = ""
) -> None:
    existing = (
        await session.exec(
            select(Channel.id).where(
                Channel.kind == "channel",
                Channel.name == name,
                Channel.id != channel_id,
            )
        )
    ).first()
    if existing is not None:
        raise ApiError("name_taken")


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


async def conversations_create(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    name = channel_name(args)
    private = boolean_argument(args, "is_private")
    await lock_names(session)
    await ensure_name_available(session, name)
    clock = await session.get(WorldMeta, "clock_us")
    assert clock is not None
    channel = Channel(
        id=("G" if private else "C") + uuid.uuid4().hex.upper(),
        name=name,
        is_private=private,
        created=int(clock.value) // 1_000_000,
        creator=user.id,
    )
    session.add(channel)
    await session.flush()
    session.add(Member(channel_id=channel.id, user_id=user.id))
    await session.commit()
    return await conversations_info(session, user, {"channel": channel.id})


async def conversations_join(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    channel = await management_channel(session, user, args, member=False)
    if channel.is_archived:
        raise ApiError("is_archived")
    joined = await session.get(Member, (channel.id, user.id))
    if joined is None:
        session.add(Member(channel_id=channel.id, user_id=user.id))
        await add_channel_event(session, channel, user.id, "channel_join")
        await session.commit()
    result = await conversations_info(session, user, {"channel": channel.id})
    if joined is not None:
        result.update(
            warning="already_in_channel",
            response_metadata={"warnings": ["already_in_channel"]},
        )
    return result


async def conversations_leave(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    channel = await management_channel(session, user, args, member=False)
    if channel.is_archived:
        raise ApiError("is_archived")
    if channel.id == "C0000GEN":
        raise ApiError("cant_leave_general")
    member = await session.get(Member, (channel.id, user.id))
    if member is None:
        return {"not_in_channel": True}
    await session.delete(member)
    await add_channel_event(session, channel, user.id, "channel_leave")
    await session.commit()
    return {}


async def conversations_invite(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    channel = await management_channel(session, user, args)
    if channel.is_archived:
        raise ApiError("is_archived")
    users = require(args, "users")
    if not isinstance(users, str):
        raise ApiError("invalid_arguments")
    validate_text(users, "invalid_arguments")
    ids = users.split(",")
    if len(ids) > 1000:
        raise ApiError("too_many_users")
    if any(not uid for uid in ids) or len(ids) != len(set(ids)):
        raise ApiError("invalid_arguments")
    force = boolean_argument(args, "force")
    valid = []
    errors = []
    for uid in ids:
        recipient = await session.get(User, uid)
        error = (
            "user_not_found"
            if recipient is None
            else "user_disabled"
            if recipient.deleted
            else "cant_invite_self"
            if uid == user.id
            else "already_in_channel"
            if await session.get(Member, (channel.id, uid))
            else None
        )
        if error:
            errors.append({"user": uid, "ok": False, "error": error})
        else:
            valid.append(uid)
    if errors and (not force or len(ids) == 1):
        if len(ids) == 1:
            raise ApiError(str(errors[0]["error"]))
        raise ApiError(str(errors[0]["error"]), errors=errors)
    for uid in valid:
        session.add(Member(channel_id=channel.id, user_id=uid))
        await add_channel_event(session, channel, uid, "channel_join", user.id)
    await session.commit()
    return await conversations_info(session, user, {"channel": channel.id})


async def conversations_rename(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    name = channel_name(args)
    await lock_names(session)
    channel = await management_channel(session, user, args)
    if channel.is_archived:
        raise ApiError("is_archived")
    # Any member may rename (Slack default); #general stays with admins/creator.
    if channel.id == "C0000GEN" and not (
        user.is_admin or user.is_owner or channel.creator == user.id
    ):
        raise ApiError("not_authorized")
    await ensure_name_available(session, name, channel.id)
    if channel.name != name:
        await add_metadata_event(
            session, channel, user, "channel_name", channel.name, name
        )
    channel.name = name
    session.add(channel)
    await session.commit()
    return await conversations_info(session, user, {"channel": channel.id})


async def set_channel_text(
    session: AsyncSession, user: User, args: dict[str, Any], key: str
) -> dict[str, Any]:
    if key == "topic":
        channel = await require_channel(
            session, user, args, "not_in_channel", lock=True
        )
        if channel.kind not in ("channel", "mpim"):
            raise ApiError("method_not_supported_for_channel_type")
    else:
        channel = await management_channel(session, user, args)
    if channel.is_archived:
        raise ApiError("is_archived")
    value = args.get(key)
    if value is None:
        raise ApiError("missing_argument")
    if not isinstance(value, str):
        raise ApiError("invalid_arguments")
    validate_text(value, "invalid_arguments")
    if len(value) > 250:
        raise ApiError("too_long")
    old_value = getattr(channel, key)
    if value == old_value:
        result = await conversations_info(session, user, {"channel": channel.id})
        result[key] = value
        return result
    subtype = f"{'group' if channel.kind == 'mpim' else 'channel'}_{key}"
    await add_metadata_event(session, channel, user, subtype, old_value, value)
    clock = await session.get(WorldMeta, "clock_us")
    assert clock is not None
    setattr(channel, key, value)
    setattr(channel, f"{key}_creator", user.id)
    setattr(channel, f"{key}_last_set", int(clock.value) // 1_000_000)
    session.add(channel)
    await session.commit()
    result = await conversations_info(session, user, {"channel": channel.id})
    result[key] = value
    return result


async def conversations_set_topic(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    return await set_channel_text(session, user, args, "topic")


async def conversations_set_purpose(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    return await set_channel_text(session, user, args, "purpose")


async def conversations_archive(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    channel = await management_channel(session, user, args)
    if channel.is_archived:
        raise ApiError("already_archived")
    if channel.id == "C0000GEN":
        raise ApiError("cant_archive_general")
    channel.is_archived = True
    session.add(channel)
    await add_channel_event(session, channel, user.id, "channel_archive")
    await session.commit()
    return {}


async def conversations_unarchive(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    channel = await management_channel(session, user, args, member=False)
    if user.is_bot:
        raise ApiError("not_allowed_token_type")
    if not channel.is_archived:
        raise ApiError("not_archived")
    channel.is_archived = False
    session.add(channel)
    if await session.get(Member, (channel.id, user.id)) is None:
        session.add(Member(channel_id=channel.id, user_id=user.id))
    await add_channel_event(session, channel, user.id, "channel_unarchive")
    await session.commit()
    return {}


async def conversations_history(
    session: AsyncSession, user: User, args: dict[str, Any], *, display: bool = False
) -> dict[str, Any]:
    channel = await require_channel(
        session, user, args, "not_in_channel", public_ok=True
    )
    channel_id = channel.id
    limit = page_limit(args)
    visible = ~col(Message.deleted)
    if display:
        live_roots = select(Message.thread_ts).where(
            Message.channel_id == channel_id,
            col(Message.thread_ts).is_not(None),
            ~col(Message.deleted),
        )
        visible = visible | col(Message.ts).in_(live_roots)
    query = select(Message).where(
        Message.channel_id == channel_id,
        col(Message.thread_ts).is_(None) | col(Message.broadcast),
        visible,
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
    messages = await message_objects(
        session, channel_id, rows[:limit], display=display, viewer=user
    )
    if display:
        messages += await ephemeral_objects(
            session,
            user,
            channel_id,
            None,
            rows[limit - 1].ts if has_more else 0,
            timestamp if cursor else None,
        )
        messages.sort(key=lambda item: ts_key(item["ts"]), reverse=True)
    return {
        "messages": messages,
        "has_more": has_more,
        "response_metadata": {"next_cursor": next_cursor},
    }


def bot_object(bot: Bot, team_id: str) -> dict[str, Any]:
    return {
        "id": bot.id,
        "deleted": bot.deleted,
        "name": bot.name,
        "updated": bot.updated,
        "app_id": bot.app_id,
        "user_id": bot.user_id,
        "icons": {
            size: f"https://chatter.test/bot-icons/{bot.id}_{size[6:]}.png"
            for size in ("image_36", "image_48", "image_72")
        },
        "team_id": team_id,
    }


async def bot_profiles(
    session: AsyncSession, user_ids: set[str]
) -> dict[str, dict[str, Any]]:
    """Message attribution fields for authors that are app bots."""
    rows = (await session.exec(select(Bot).where(col(Bot.user_id).in_(user_ids)))).all()
    if not rows:
        return {}
    team = await session.get(WorldMeta, "team_id")
    team_id = team.value if team else ""
    return {
        bot.user_id: {
            "bot_id": bot.id,
            "app_id": bot.app_id,
            "bot_profile": {
                key: value
                for key, value in bot_object(bot, team_id).items()
                if key != "user_id"
            },
        }
        for bot in rows
    }


async def ephemeral_objects(
    session: AsyncSession,
    viewer: User,
    channel_id: str,
    thread_ts: int | None,
    lower: int,
    upper: int | None,
) -> list[dict[str, Any]]:
    """UI-only projection of the viewer's ephemeral messages in a ts window."""
    query = select(Ephemeral).where(
        Ephemeral.channel_id == channel_id,
        Ephemeral.user_id == viewer.id,
        Ephemeral.ts >= lower,
        col(Ephemeral.thread_ts).is_(None)
        if thread_ts is None
        else Ephemeral.thread_ts == thread_ts,
    )
    if upper is not None:
        query = query.where(Ephemeral.ts <= upper)
    rows = (await session.exec(query)).all()
    bots = await bot_profiles(session, {row.author_id for row in rows})
    result = []
    for row in rows:
        item: dict[str, Any] = {
            "type": "message",
            "user": row.author_id,
            "text": row.text,
            "ts": make_ts(row.ts, None),
            "is_ephemeral": True,
        }
        item.update(bots.get(row.author_id, {}))
        if row.blocks is not None:
            item["blocks"] = row.blocks
        if row.thread_ts is not None:
            item["thread_ts"] = make_ts(row.thread_ts, None)
        result.append(item)
    return result


async def message_objects(
    session: AsyncSession,
    channel_id: str,
    rows: list[Message],
    *,
    display: bool = False,
    viewer: User | None = None,
) -> list[dict[str, Any]]:
    page_ts = [row.ts for row in rows]
    reply_stats = (
        await session.exec(
            select(Message.thread_ts, func.count(), func.max(Message.ts))
            .where(
                Message.channel_id == channel_id,
                col(Message.thread_ts).in_(page_ts),
                ~col(Message.deleted),
            )
            .group_by(col(Message.thread_ts))
        )
    ).all()
    reply_counts = {root: count for root, count, _ in reply_stats}
    # B3 TH6: latest_reply on thread parents for the UI ("Last reply today at …").
    latest_replies = {root: latest for root, _, latest in reply_stats}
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
    from chatter.files import message_files

    files = await message_files(session, channel_id, page_ts)
    pinned: dict[int, str] = {}
    starred: set[int] = set()
    if display and viewer is not None:
        from chatter.saved import display_marks

        pinned, starred = await display_marks(session, viewer, channel_id, page_ts)
    bots = await bot_profiles(session, {row.user_id for row in rows})
    subscribed: set[int] = set()
    if display and viewer is not None:
        from chatter.threads import subscribed_roots

        subscribed = await subscribed_roots(
            session,
            viewer,
            channel_id,
            [
                row.ts
                for row in rows
                if row.thread_ts is None
                and (reply_counts.get(row.ts) or row.user_id == viewer.id)
            ],
        )
    messages = []
    for row in rows:
        if row.deleted:
            ts = make_ts(row.ts, None)
            messages.append(
                {
                    "ts": ts,
                    "thread_ts": ts,
                    "deleted": True,
                    "reply_count": reply_counts.get(row.ts, 0),
                }
            )
            continue
        message: dict[str, Any] = {
            "type": "message",
            "user": row.user_id,
            "text": row.text,
            "ts": make_ts(row.ts, None),
        }
        if row.user_id in bots:
            message.update(bots[row.user_id])
        if row.blocks is not None:
            message["blocks"] = row.blocks
        if row.ts in files:
            message.update(files=files[row.ts], upload=True, display_as_bot=False)
        if row.forward_snapshot is not None:
            snapshot = copy.deepcopy(row.forward_snapshot)
            attachment = {
                "author_name": snapshot["author_name"],
                "text": snapshot["text"],
                "fallback": snapshot["text"],
                "title": "Private channel"
                if snapshot["is_private"] and snapshot["kind"] == "channel"
                else snapshot["label"],
                "title_link": snapshot["permalink"],
                "ts": snapshot["ts"],
            }
            if snapshot["blocks"] is not None:
                attachment["blocks"] = snapshot["blocks"]
            message["attachments"] = [attachment]
            if display:
                assert viewer is not None
                message["forward_snapshot"] = await snapshot_projection(
                    session, viewer, snapshot
                )
        if display:
            assert viewer is not None
            message["message_link"] = (
                await message_link_projection(session, viewer, row.message_link)
                if row.message_link is not None
                else None
            )
        if row.ts in pinned:
            message.update(pinned_to=[channel_id], pinned_by=pinned[row.ts])
        if row.ts in starred:
            message["is_starred"] = True
        if row.subtype in ("group_name", "channel_name"):
            message.update(
                subtype=row.subtype, old_name=row.old_value, name=row.new_value
            )
        elif row.subtype in ("group_topic", "channel_topic"):
            message.update(subtype=row.subtype, topic=row.new_value)
        elif row.subtype == "channel_purpose":
            message.update(subtype=row.subtype, purpose=row.new_value)
        elif row.subtype in MEMBERSHIP_EVENTS:
            message["subtype"] = row.subtype
            if row.old_value:
                message["inviter"] = row.old_value
        if row.edited_ts is not None:
            message["edited"] = {
                "user": row.user_id,
                "ts": make_ts(row.edited_ts, None),
            }
        replies = reply_counts.get(row.ts, 0)
        if row.thread_ts is not None:
            message["thread_ts"] = make_ts(row.thread_ts, None)
            if row.broadcast:
                message["subtype"] = "thread_broadcast"
        elif replies:
            message.update(thread_ts=message["ts"], reply_count=replies)
            if display:
                message["latest_reply"] = make_ts(latest_replies[row.ts], None)
            if display and viewer is not None:
                message["subscribed"] = row.ts in subscribed
        elif display and viewer is not None and row.user_id == viewer.id:
            # B3 MS3: own messages offer "Turn off notifications for replies" too.
            message["subscribed"] = row.ts in subscribed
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


async def next_message_ts(session: AsyncSession, channel_id: str) -> str:
    clock = await session.get(WorldMeta, "clock_us")
    assert clock is not None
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
    return make_ts(int(clock.value), make_ts(last, None) if last is not None else None)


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


async def validate_post_message(
    session: AsyncSession,
    user: User,
    args: dict[str, Any],
    *,
    trusted_snapshot: dict[str, Any] | None = None,
    has_files: bool = False,
    allow_broadcast: bool = False,
) -> tuple[Channel, str, list[dict[str, Any]] | None, int | None]:
    channel = await require_channel(session, user, args, "not_in_channel", lock=True)
    if channel.is_archived:
        raise ApiError("is_archived")
    if any(
        key in args
        for key in (
            "attachments",
            "forward_snapshot",
            "message_link",
            "allow_empty",
            "markdown_text",
            "file_ids",
            "metadata",
        )
    ) or ("reply_broadcast" in args and not allow_broadcast):
        raise ApiError("invalid_arguments")
    blocks = validate_blocks(args.get("blocks"))
    body = args.get("text")
    if body is None and blocks is not None and blocks:
        body = fallback(blocks)
    if (body is None or body == "") and not bool(blocks):
        if trusted_snapshot is None and not has_files:
            raise ApiError("no_text")
        body = ""
    if not isinstance(body, str):
        raise ApiError("invalid_arguments")
    validate_text(body, "invalid_arguments")
    parent_ts = None
    if "thread_ts" in args:
        target_ts = timestamp_value(args["thread_ts"], "invalid_arguments")
        target = await session.get(Message, (channel.id, target_ts))
        if (
            target is None
            or target.subtype is not None
            or (target.deleted and target.thread_ts is not None)
        ):
            raise ApiError("invalid_arguments")
        parent_ts = target.thread_ts if target.thread_ts is not None else target.ts
        parent = await session.get(Message, (channel.id, parent_ts))
        if parent is None or parent.thread_ts is not None:
            raise ApiError("invalid_arguments")
    return channel, body, blocks, parent_ts


async def chat_post_message(
    session: AsyncSession,
    user: User,
    args: dict[str, Any],
    *,
    commit: bool = True,
    trusted_snapshot: dict[str, Any] | None = None,
    trusted_message_link: dict[str, Any] | None = None,
    trusted_files: list[Any] | None = None,
    display: bool = False,
) -> dict[str, Any]:
    channel, body, blocks, parent_ts = await validate_post_message(
        session,
        user,
        args,
        trusted_snapshot=trusted_snapshot,
        has_files=bool(trusted_files),
        allow_broadcast=True,
    )
    # Parity batch 3 (F5): Slack accepts booleans and "true"/"1" strings.
    broadcast = args.get("reply_broadcast", False)
    if isinstance(broadcast, str) and broadcast.lower() in (
        "true",
        "1",
        "false",
        "0",
        "",
    ):
        broadcast = broadcast.lower() in ("true", "1")
    if not isinstance(broadcast, bool):
        raise ApiError("invalid_arguments")
    ts = await next_message_ts(session, channel.id)
    message = Message(
        channel_id=channel.id,
        ts=timestamp_value(ts, "invalid_arguments"),
        user_id=user.id,
        text=body,
        blocks=blocks,
        thread_ts=parent_ts,
        forward_snapshot=copy.deepcopy(trusted_snapshot),
        message_link=copy.deepcopy(trusted_message_link),
        broadcast=bool(broadcast and parent_ts is not None),
    )
    session.add(message)
    await session.flush()
    if parent_ts is not None:
        from chatter.threads import auto_follow

        await auto_follow(session, channel.id, parent_ts, user.id, body)
    if trusted_files:
        from chatter.files import share

        share(trusted_files, channel.id, message.ts, parent_ts)
        for row in trusted_files:
            session.add(row)
        await session.flush()
    from chatter.unreads import set_marker

    # Posting reads everything up to the new message, as in Slack.
    await set_marker(
        session,
        user.id,
        channel.id,
        message.ts,
        thread_ts=parent_ts or 0,
        forward_only=True,
    )
    if commit:
        await session.commit()
    return {
        "channel": channel.id,
        "ts": ts,
        "message": (
            await message_objects(
                session, channel.id, [message], display=display, viewer=user
            )
        )[0],
    }


async def mutation_target(
    session: AsyncSession, user: User, args: dict[str, Any], action: str
) -> tuple[Channel, Message]:
    channel = await require_channel(session, user, args, "no_permission", lock=True)
    if channel.is_archived:
        raise ApiError("is_inactive")
    ts = timestamp_value(require(args, "ts"), "message_not_found")
    message = await session.get(Message, (channel.id, ts))
    if message is None or message.deleted or message.subtype is not None:
        raise ApiError("message_not_found")
    if message.user_id != user.id:
        raise ApiError(f"cant_{action}_message")
    return channel, message


async def chat_update(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    channel, message = await mutation_target(session, user, args, "update")
    removing = "attachments" in args
    if removing and (
        args["attachments"] != []
        or (message.forward_snapshot is None and message.message_link is None)
    ):
        raise ApiError("invalid_arguments")
    if any(
        key in args
        for key in (
            "forward_snapshot",
            "message_link",
            "allow_empty",
            "markdown_text",
            "reply_broadcast",
            "file_ids",
            "metadata",
        )
    ):
        raise ApiError("invalid_arguments")
    blocks = validate_blocks(args["blocks"]) if "blocks" in args else None
    body = args.get("text")
    if "blocks" in args and blocks is not None and blocks and body is None:
        body = fallback(blocks)
    elif "blocks" in args and blocks == [] and body is None:
        body = message.text
    if body is None or (
        body == ""
        and not bool(blocks)
        and not ("blocks" in args and blocks == [] and args.get("text") is None)
        and not (
            message.forward_snapshot is not None and not removing and "text" in args
        )
    ):
        raise ApiError("no_text")
    if not isinstance(body, str):
        raise ApiError("invalid_arguments")
    validate_text(body, "invalid_arguments")
    if len(body) > 4000:
        raise ApiError("msg_too_long")
    if removing and not body and not blocks:
        raise ApiError("no_text")
    if message.message_link is not None:
        message.message_link = sync_existing_link_body(
            message.message_link, body, blocks, remove_link_preview=removing
        )
        if message.message_link is None or removing:
            message.forward_snapshot = None
    elif removing:
        message.forward_snapshot = None
    if not body and not blocks and message.forward_snapshot is None:
        raise ApiError("no_text")
    clock = await session.get(WorldMeta, "clock_us")
    assert clock is not None
    previous = max(message.ts, message.edited_ts or 0)
    message.edited_ts = timestamp_value(
        make_ts(int(clock.value), make_ts(previous, None)), "invalid_arguments"
    )
    message.text = body
    message.blocks = blocks
    session.add(message)
    await session.commit()
    result_message = (await message_objects(session, channel.id, [message]))[0]
    if removing:
        result_message["attachments"] = []
    return {
        "channel": channel.id,
        "ts": make_ts(message.ts, None),
        "text": body,
        "message": result_message,
    }


async def chat_delete(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    channel, message = await mutation_target(session, user, args, "delete")
    message.deleted = True
    message.text = ""
    message.blocks = None
    message.forward_snapshot = None
    message.message_link = None
    message.edited_ts = None
    session.add(message)
    from chatter.files import delete_rows
    from chatter.models import File

    # Deleting the sharing message also deletes its files.
    await delete_rows(
        session,
        list(
            (
                await session.exec(
                    select(File).where(
                        File.channel_id == channel.id, File.message_ts == message.ts
                    )
                )
            ).all()
        ),
    )
    await session.execute(  # ty: ignore[deprecated]
        delete(Reaction).where(
            col(Reaction.channel_id) == channel.id,
            col(Reaction.message_ts) == message.ts,
        )
    )
    await session.commit()
    return {"channel": channel.id, "ts": make_ts(message.ts, None)}


async def conversations_replies(
    session: AsyncSession, user: User, args: dict[str, Any], *, display: bool = False
) -> dict[str, Any]:
    channel = await require_channel(
        session, user, args, "no_permission", public_ok=True
    )
    timestamp = timestamp_value(require(args, "ts"), "thread_not_found")
    target = await session.get(Message, (channel.id, timestamp))
    if (
        target is None
        or target.subtype is not None
        or (target.deleted and (not display or target.thread_ts is not None))
    ):
        raise ApiError("thread_not_found")
    parent_ts = target.thread_ts if target.thread_ts is not None else target.ts
    parent = await session.get(Message, (channel.id, parent_ts))
    if parent is None or (parent.deleted and not display):
        raise ApiError("thread_not_found")
    query = select(Message).where(
        Message.channel_id == channel.id,
        (~col(Message.deleted)) | ((col(Message.ts) == parent_ts) & display),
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
    messages = await message_objects(
        session, channel.id, rows[:limit], display=display, viewer=user
    )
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


# --- B1 (CH2, CH3): Details › Settings "Delete this channel" and "Change to a
# private channel". Slack only offers these as admin.conversations.* APIs, so
# Chatter serves them on private /ui routes (register_channel_admin_routes).


async def delete_channel(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    from sqlalchemy import update
    from sqlmodel import SQLModel

    channel = await management_channel(session, user, args, member=False)
    if channel.id == "C0000GEN":
        raise ApiError("cant_delete_general")
    if not (user.is_admin or user.is_owner or channel.creator == user.id):
        raise ApiError("not_authorized")
    # Messages and conversation state go; uploaded files stay (Slack's note).
    for table in reversed(SQLModel.metadata.sorted_tables):
        if table.name == "channel" or "channel_id" not in table.c:
            continue
        if table.name == "file":
            await session.exec(
                update(table)
                .where(table.c.channel_id == channel.id)
                .values(channel_id=None)  # type: ignore[call-overload]
            )
        else:
            await session.exec(delete(table).where(table.c.channel_id == channel.id))  # type: ignore[call-overload]
    await session.delete(channel)
    await session.commit()
    return {}


async def convert_to_private(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    channel = await management_channel(session, user, args)
    if channel.is_archived:
        raise ApiError("is_archived")
    if channel.is_private:
        raise ApiError("already_private")
    if channel.id == "C0000GEN":
        raise ApiError("cant_convert_general")
    channel.is_private = True
    session.add(channel)
    await session.commit()
    return await conversations_info(session, user, {"channel": channel.id})


def register_channel_admin_routes(app: Any) -> None:
    from fastapi import HTTPException, Request

    from chatter.models import Token

    @app.post("/ui/channel-delete")
    @app.post("/ui/channel-convert-private")
    async def channel_admin(request: Request) -> dict[str, object]:
        header = request.headers.get("authorization", "")
        token = header.removeprefix("Bearer ") if header.startswith("Bearer ") else ""
        if not token or "\0" in token:
            raise HTTPException(status_code=401, detail="Unauthorized")
        async with app.state.sessions() as session:
            credential = await session.get(Token, token)
            user = await session.get(User, credential.user_id) if credential else None
            if user is None or user.deleted:
                raise HTTPException(status_code=401, detail="Unauthorized")
            try:
                try:
                    body = await request.json()
                except ValueError:
                    raise ApiError("invalid_arguments") from None
                if not isinstance(body, dict):
                    raise ApiError("invalid_arguments")
                action = (
                    delete_channel
                    if request.url.path == "/ui/channel-delete"
                    else convert_to_private
                )
                return {"ok": True, **await action(session, user, body)}
            except ApiError as exc:
                await session.rollback()
                return {"ok": False, "error": exc.code}
