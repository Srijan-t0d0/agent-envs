"""Create, rename, archive and delete channels, and change their members."""

import re
import uuid
from typing import Any

from fastapi import FastAPI, Request
from pydantic import BaseModel
from sqlalchemy import delete, func
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from chatter.arguments import boolean_argument, require, validate_text
from chatter.channel_access import management_channel, require_channel
from chatter.channel_events import add_channel_event, add_metadata_event
from chatter.clock import world_seconds
from chatter.conversations import conversations_info
from chatter.models import Channel, Member, User
from chatter.ui_auth import current_user, json_body
from chatter.wire import ApiError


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


async def conversations_create(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    name = channel_name(args)
    private = boolean_argument(args, "is_private")
    await lock_names(session)
    await ensure_name_available(session, name)
    now = await world_seconds(session)
    channel = Channel(
        id=("G" if private else "C") + uuid.uuid4().hex.upper(),
        name=name,
        is_private=private,
        created=now,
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
    now = await world_seconds(session)
    setattr(channel, key, value)
    setattr(channel, f"{key}_creator", user.id)
    setattr(channel, f"{key}_last_set", now)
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


# --- Details › Settings "Delete this channel" and "Change to a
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
                .values(channel_id=None)
            )
        else:
            await session.exec(delete(table).where(table.c.channel_id == channel.id))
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


class ReplacePrivateChannel(BaseModel):
    channel: str
    users: list[str]


def register_replace_route(app: FastAPI) -> None:
    @app.post("/ui/replace-private-channel")
    async def replace_private_channel(
        request: Request, body: ReplacePrivateChannel
    ) -> dict[str, object]:
        async with app.state.sessions() as session:
            user = await current_user(request, session)
            try:
                await lock_names(session)
                old = await management_channel(session, user, {"channel": body.channel})
                if not old.is_private:
                    raise ApiError("invalid_channel_type")
                if old.is_archived:
                    raise ApiError("is_archived")
                if old.creator != user.id:
                    raise ApiError("not_authorized")
                name = channel_name({"name": old.name})
                await ensure_name_available(session, name, old.id)
                if (
                    not body.users
                    or len(body.users) > 1000
                    or len(set(body.users)) != len(body.users)
                ):
                    raise ApiError("invalid_arguments")
                members = set(
                    (
                        await session.exec(
                            select(Member.user_id).where(Member.channel_id == old.id)
                        )
                    ).all()
                )
                for uid in body.users:
                    if not uid or "\0" in uid:
                        raise ApiError("invalid_arguments")
                    recipient = await session.get(User, uid)
                    if recipient is None:
                        raise ApiError("user_not_found")
                    if recipient.deleted:
                        raise ApiError("user_disabled")
                    if uid in members:
                        raise ApiError("already_in_channel")
                number = 1
                while True:
                    suffix = "-archived" + (f"-{number}" if number > 1 else "")
                    archived_name = name[: 80 - len(suffix)] + suffix
                    existing = (
                        await session.exec(
                            select(Channel.id).where(
                                Channel.kind == "channel", Channel.name == archived_name
                            )
                        )
                    ).first()
                    if existing is None:
                        break
                    number += 1
                now = await world_seconds(session)
                old.name = archived_name
                old.is_archived = True
                session.add(old)
                fresh = Channel(
                    id="G" + uuid.uuid4().hex.upper(),
                    name=name,
                    is_private=True,
                    created=now,
                    creator=user.id,
                )
                session.add(fresh)
                await session.flush()
                for uid in members | set(body.users):
                    session.add(Member(channel_id=fresh.id, user_id=uid))
                await session.commit()
                return {
                    "ok": True,
                    "channel": {"id": fresh.id, "name": name},
                    "archived": {"id": old.id, "name": archived_name},
                }
            except ApiError as exc:
                await session.rollback()
                return {"ok": False, "error": exc.code}


def register_channel_admin_routes(app: FastAPI) -> None:
    @app.post("/ui/channel-delete")
    @app.post("/ui/channel-convert-private")
    async def channel_admin(request: Request) -> dict[str, object]:
        async with app.state.sessions() as session:
            user = await current_user(request, session)
            try:
                body = await json_body(request)
                action = (
                    delete_channel
                    if request.url.path == "/ui/channel-delete"
                    else convert_to_private
                )
                return {"ok": True, **await action(session, user, body)}
            except ApiError as exc:
                await session.rollback()
                return {"ok": False, "error": exc.code}
