"""Naming a group conversation, alone or with its next message."""

import unicodedata
from typing import Any

from fastapi import FastAPI, Request
from pydantic import BaseModel
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from chatter.channel_events import add_metadata_event
from chatter.messages import chat_post_message
from chatter.models import Channel, Member, User
from chatter.ui_auth import current_user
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


class GroupName(BaseModel):
    channel: str
    name: str
    only_if_empty: bool = False
    expected_name: str | None = None


class GroupSend(BaseModel):
    channel: str
    text: str
    blocks: Any = None
    name: str
    expected_name: str


def register_ui_routes(app: FastAPI) -> None:
    @app.post("/ui/group-name")
    async def group_name(request: Request, body: GroupName) -> dict[str, object]:
        async with app.state.sessions() as session:
            user = await current_user(request, session)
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
        async with app.state.sessions() as session:
            user = await current_user(request, session)
            try:
                channel, name = await locked_group(
                    session, user, body.channel, body.name, body.expected_name
                )
                result = await chat_post_message(
                    session,
                    user,
                    {
                        "channel": channel.id,
                        "text": body.text,
                        **(
                            {"blocks": body.blocks}
                            if "blocks" in body.model_fields_set
                            else {}
                        ),
                    },
                    commit=False,
                )
                await update_group_name(session, user, channel, name)
                await session.commit()
                return {"ok": True, **result}
            except ApiError as exc:
                await session.rollback()
                return {"ok": False, "error": exc.code, **exc.fields}
