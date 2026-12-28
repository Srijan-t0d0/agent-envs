"""The private route that forwards a message now or on a schedule."""

import uuid
from typing import Any

from fastapi import FastAPI, Request
from sqlmodel import select

from chatter import compose_drafts
from chatter.arguments import validate_text
from chatter.clock import lock_clock
from chatter.forwarding import (
    append_link,
    build_message_link,
    build_source,
    project_private_payload,
)
from chatter.messages import chat_post_message
from chatter.models import Channel, Member, ScheduledMessage
from chatter.rich_text import validate_blocks
from chatter.scheduled_ui import local_time, remember_custom_time
from chatter.scheduling import enqueue, pending_projection
from chatter.ui_auth import current_user, json_body
from chatter.wire import ApiError


def channel_id_of(body: dict[str, Any], key: str) -> str:
    value = body.get(key)
    if not isinstance(value, str) or not value:
        raise ApiError("invalid_arguments")
    validate_text(value, "invalid_arguments")
    return value


def register_ui_routes(app: FastAPI) -> None:
    @app.post("/ui/forward")
    async def forward(request: Request) -> dict[str, object]:
        async with app.state.sessions() as session:
            user = await current_user(request, session)
            try:
                body = await json_body(request)
                if set(body) - {
                    "source_channel",
                    "source_ts",
                    "channel",
                    "text",
                    "blocks",
                    "id",
                    "date",
                    "time",
                    "remember_time",
                }:
                    raise ApiError("invalid_arguments")
                schedule_keys = {"id", "date", "time"} & body.keys()
                if (schedule_keys and schedule_keys != {"id", "date", "time"}) or (
                    not schedule_keys and "remember_time" in body
                ):
                    raise ApiError("invalid_arguments")
                if schedule_keys:
                    ident = body["id"]
                    if not isinstance(ident, str):
                        raise ApiError("invalid_arguments")
                    try:
                        if str(uuid.UUID(ident)) != ident:
                            raise ValueError
                    except ValueError:
                        raise ApiError("invalid_arguments") from None
                    when = local_time(user, body)
                    await lock_clock(session)
                    if await compose_drafts.locked(session, user, ident) is not None:
                        raise ApiError("invalid_arguments")
                    if (
                        await session.get(ScheduledMessage, ident, with_for_update=True)
                        is not None
                    ):
                        raise ApiError("invalid_arguments")
                source_id = channel_id_of(body, "source_channel")
                dest_id = channel_id_of(body, "channel")
                channels = {}
                for channel_id in sorted({source_id, dest_id}):
                    channel = (
                        await session.exec(
                            select(Channel)
                            .where(Channel.id == channel_id)
                            .with_for_update()
                            .execution_options(populate_existing=True)
                        )
                    ).first()
                    member = await session.get(
                        Member, (channel_id, user.id), populate_existing=True
                    )
                    if channel is None or member is None:
                        raise ApiError("channel_not_found")
                    channels[channel_id] = channel
                source, dest = channels[source_id], channels[dest_id]
                if dest.kind not in ("channel", "im"):
                    raise ApiError("invalid_channel_type")
                if dest.is_archived:
                    raise ApiError("is_archived")
                if schedule_keys:
                    comment = body.get("text", "")
                    if not isinstance(comment, str):
                        raise ApiError("invalid_arguments")
                    validate_text(comment, "invalid_arguments")
                    blocks = validate_blocks(body.get("blocks"))
                    link = await build_message_link(
                        session, user, source.id, body.get("source_ts")
                    )
                    text, blocks = append_link(comment, blocks, link)
                    row = await enqueue(
                        session,
                        user,
                        {
                            "channel": dest.id,
                            "text": text,
                            "blocks": blocks,
                            "post_at": when,
                        },
                        origin="ui",
                        private_id=ident,
                        author_text=text,
                        trusted_message_link=link,
                        require_new_id=True,
                    )
                    await remember_custom_time(session, user, body, when)
                    await session.commit()
                    return await project_private_payload(
                        session,
                        user,
                        {"ok": True, "scheduled": pending_projection(row)},
                    )
                _, snapshot = await build_source(
                    session, user, source.id, body.get("source_ts"), immediate=True
                )
                args: dict[str, Any] = {
                    key: body[key]
                    for key in ("channel", "text", "blocks")
                    if key in body
                }
                result = await chat_post_message(
                    session, user, args, trusted_snapshot=snapshot, display=True
                )
                return {"ok": True, **result}
            except ApiError as exc:
                await session.rollback()
                return {"ok": False, "error": exc.code, **exc.fields}
