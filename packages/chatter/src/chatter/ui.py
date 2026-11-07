"""Authenticated internal Chatter UI contracts alongside the public API."""

import unicodedata
import uuid

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import func
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from chatter.api import create_app
from chatter.conversations import (
    add_metadata_event,
    channel_name,
    chat_post_message,
    conversations_history,
    conversations_replies,
    ensure_name_available,
    lock_names,
    management_channel,
)
from chatter.models import Channel, Emoji, Member, Message, Token, User, WorldMeta
from chatter.wire import ApiError


class ReplacePrivateChannel(BaseModel):
    channel: str
    users: list[str]


class GroupName(BaseModel):
    channel: str
    name: str
    only_if_empty: bool = False
    expected_name: str | None = None


class GroupSend(BaseModel):
    channel: str
    text: str
    name: str
    expected_name: str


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
    if only_if_empty and channel.group_display_name:
        raise ApiError("name_already_set")
    if expected_name is not None and channel.group_display_name != expected_name:
        raise ApiError("name_changed")
    return channel, name


async def update_group_name(
    session: AsyncSession, user: User, channel: Channel, name: str
) -> None:
    old = channel.group_display_name
    if old != name:
        await add_metadata_event(session, channel, user, "group_name", old, name)
        channel.group_display_name = name
        session.add(channel)


class PublicUser(BaseModel):
    id: str
    name: str
    real_name: str
    display_name: str
    is_bot: bool
    deleted: bool


class Bootstrap(BaseModel):
    world_time: int
    current_user_id: str
    users: list[PublicUser]
    emoji_names: list[str]
    recent_channels: list[str]


def create_ui_app(url: str) -> FastAPI:
    app = create_app(url)

    @app.get("/ui/bootstrap")
    async def bootstrap(request: Request) -> Bootstrap:
        header = request.headers.get("authorization", "")
        token = header.removeprefix("Bearer ") if header.startswith("Bearer ") else ""
        if not token or "\0" in token:
            raise HTTPException(status_code=401, detail="Unauthorized")
        async with app.state.sessions() as session:
            credential = await session.get(Token, token)
            user = (
                await session.get(User, credential.user_id)
                if credential is not None
                else None
            )
            if user is None or user.deleted:
                raise HTTPException(status_code=401, detail="Unauthorized")
            users = (await session.exec(select(User))).all()
            clock = await session.get(WorldMeta, "clock_us")
            assert clock is not None
            return Bootstrap(
                world_time=int(clock.value) // 1_000_000,
                current_user_id=user.id,
                recent_channels=list(
                    (
                        await session.exec(
                            select(Message.channel_id)
                            .join(
                                Member,
                                col(Member.channel_id) == col(Message.channel_id),
                            )
                            .where(Member.user_id == user.id)
                            .group_by(Message.channel_id)
                            .order_by(func.max(Message.ts).desc())
                        )
                    ).all()
                ),
                emoji_names=list(
                    (await session.exec(select(Emoji.name).order_by(Emoji.name))).all()
                ),
                users=[
                    PublicUser.model_validate(item, from_attributes=True)
                    for item in users
                ],
            )

    @app.get("/ui/history")
    @app.get("/ui/replies")
    async def display_messages(request: Request) -> dict[str, object]:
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
                handler = (
                    conversations_history
                    if request.url.path.endswith("history")
                    else conversations_replies
                )
                return {
                    "ok": True,
                    **await handler(
                        session, user, dict(request.query_params), display=True
                    ),
                }
            except ApiError as exc:
                return {"ok": False, "error": exc.code, **exc.fields}

    @app.post("/ui/group-name")
    async def group_name(request: Request, body: GroupName) -> dict[str, object]:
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
                channel, name = await locked_group(
                    session,
                    user,
                    body.channel,
                    body.name,
                    body.expected_name,
                    body.only_if_empty,
                )
                await update_group_name(session, user, channel, name)
                await session.commit()
                return {"ok": True, "channel": channel.id, "name": name}
            except ApiError as exc:
                await session.rollback()
                return {"ok": False, "error": exc.code}

    @app.post("/ui/group-send")
    async def group_send(request: Request, body: GroupSend) -> dict[str, object]:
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
                channel, name = await locked_group(
                    session, user, body.channel, body.name, body.expected_name
                )
                result = await chat_post_message(
                    session,
                    user,
                    {"channel": channel.id, "text": body.text},
                    commit=False,
                )
                await update_group_name(session, user, channel, name)
                await session.commit()
                return {"ok": True, **result}
            except ApiError as exc:
                await session.rollback()
                return {"ok": False, "error": exc.code, **exc.fields}

    @app.post("/ui/replace-private-channel")
    async def replace_private_channel(
        request: Request, body: ReplacePrivateChannel
    ) -> dict[str, object]:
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
                clock = await session.get(WorldMeta, "clock_us")
                assert clock is not None
                old.name = archived_name
                old.is_archived = True
                session.add(old)
                fresh = Channel(
                    id="G" + uuid.uuid4().hex.upper(),
                    name=name,
                    is_private=True,
                    created=int(clock.value) // 1_000_000,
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

    return app
