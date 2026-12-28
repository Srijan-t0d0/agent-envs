"""Authenticated internal Chatter UI contracts alongside the public API."""

import unicodedata
import uuid
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import func
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from chatter import channel_prefs, compose_drafts, identity
from chatter.api import create_app
from chatter.arguments import validate_text
from chatter.conversations import (
    add_metadata_event,
    channel_name,
    chat_post_message,
    conversations_history,
    conversations_open,
    conversations_replies,
    ensure_name_available,
    lock_names,
    management_channel,
)
from chatter.drafts import get_draft, list_drafts, save_draft, send_draft
from chatter.forwarding import (
    append_link,
    build_message_link,
    build_source,
    lock_channels,
    project_private_payload,
    resolve_delivery_link,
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
    blocks: Any = None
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


class PublicUser(BaseModel):
    id: str
    name: str
    real_name: str
    display_name: str
    is_bot: bool
    deleted: bool
    # V7 public identity; email/phone stay out of this projection.
    title: str = ""
    pronouns: str = ""
    status_text: str = ""
    status_emoji: str = ""
    status_expiration: int = 0
    presence: str = "auto"
    dnd_snooze_until: int = 0


class Bootstrap(BaseModel):
    world_time: int
    current_user_id: str
    preferences: dict[str, str | bool | list[str]]
    users: list[PublicUser]
    emoji_names: list[str]
    recent_channels: list[str]
    # Batch 4: per-user conversation stars and notification prefs (sidebar).
    starred_channels: list[str] = []
    muted_channels: list[str] = []
    channel_notifications: dict[str, str] = {}


def create_ui_app(url: str) -> FastAPI:
    app = create_app(url)
    from chatter.saved import register_ui_routes

    register_ui_routes(app)
    identity.register_ui_routes(app)
    channel_prefs.register_ui_routes(app)
    # B1 (CH2, CH3): delete channel / change to private.
    from chatter.conversations import register_channel_admin_routes

    register_channel_admin_routes(app)
    from chatter import sidebar

    sidebar.register_ui_routes(app)
    from chatter import threads

    threads.register_ui_routes(app)
    # Batch 6: Activity per-row / mark-all read state.
    from chatter import unreads as activity_unreads

    activity_unreads.register_ui_routes(app)

    @app.get("/ui/sent")
    @app.get("/ui/scheduled")
    @app.post("/ui/draft-schedule")
    @app.post("/ui/compose-draft-schedule")
    @app.post("/ui/scheduled-edit")
    @app.post("/ui/scheduled-update")
    @app.post("/ui/scheduled-reschedule")
    @app.post("/ui/scheduled-send")
    @app.post("/ui/scheduled-cancel")
    @app.post("/ui/scheduled-delete")
    async def scheduled(request: Request) -> dict[str, object]:
        from chatter import scheduled_ui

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
                if request.method == "GET":
                    if request.url.path == "/ui/sent":
                        from chatter.arguments import page_cursor
                        from chatter.scheduling import integer
                        from chatter.sent_ui import list_sent

                        args = dict(request.query_params)
                        result = await list_sent(
                            session,
                            user.id,
                            cursor=page_cursor(args),
                            limit=integer(args.get("limit", 100), "invalid_limit"),
                        )
                        clock = await session.get(WorldMeta, "clock_us")
                        assert clock is not None
                        return await project_private_payload(
                            session,
                            user,
                            {
                                "ok": True,
                                **result,
                                "world_time": int(clock.value) // 1_000_000,
                                "timezone": {
                                    "name": user.tz,
                                    "label": user.tz_label,
                                    "offset": user.tz_offset,
                                },
                            },
                        )
                    return await project_private_payload(
                        session,
                        user,
                        {
                            "ok": True,
                            **await scheduled_ui.list_scheduled(session, user),
                        },
                    )
                try:
                    body = await request.json()
                except ValueError:
                    raise ApiError("invalid_arguments") from None
                if not isinstance(body, dict) or any(
                    key in body
                    for key in (
                        "message_link",
                        "forward_snapshot",
                        "remove_link_preview",
                    )
                ):
                    raise ApiError("invalid_arguments")
                if request.url.path == "/ui/draft-schedule":
                    result = await scheduled_ui.draft_schedule(session, user, body)
                elif request.url.path == "/ui/compose-draft-schedule":
                    result = await scheduled_ui.compose_schedule(session, user, body)
                else:
                    action = request.url.path.removeprefix("/ui/scheduled-")
                    result = await scheduled_ui.action(session, user, action, body)
                return await project_private_payload(
                    session, user, {"ok": True, **result}
                )
            except ApiError as exc:
                result = await project_private_payload(
                    session, user, {"ok": False, "error": exc.code, **exc.fields}
                )
                await session.rollback()
                return result

    @app.api_route("/ui/compose-draft", methods=["GET", "POST"])
    @app.post("/ui/compose-send")
    @app.get("/ui/compose-drafts")
    async def compose(request: Request) -> dict[str, object]:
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
                if request.url.path == "/ui/compose-drafts":
                    return await project_private_payload(
                        session,
                        user,
                        {
                            "ok": True,
                            "drafts": await compose_drafts.list_drafts(session, user),
                        },
                    )
                if request.method == "GET":
                    return await project_private_payload(
                        session,
                        user,
                        {
                            "ok": True,
                            "draft": await compose_drafts.get_draft(
                                session, user, request.query_params.get("id")
                            ),
                        },
                    )
                try:
                    body = await request.json()
                except ValueError:
                    raise ApiError("invalid_arguments") from None
                if not isinstance(body, dict):
                    raise ApiError("invalid_arguments")
                if request.url.path != "/ui/compose-send":
                    return await project_private_payload(
                        session,
                        user,
                        {
                            "ok": True,
                            "draft": await compose_drafts.save_draft(
                                session, user, body
                            ),
                        },
                    )
                if "remove_link_preview" in body:
                    raise ApiError("invalid_arguments")
                data = compose_drafts.validate(body, user)
                draft = await compose_drafts.locked(session, user, data["id"])
                current = compose_drafts.projection(data["id"], draft)
                if draft is not None and draft.scheduled_id is not None:
                    raise ApiError("draft_conflict", draft=current)
                if draft is None or any(data[key] != current[key] for key in data):
                    raise ApiError("draft_conflict", draft=current)
                if draft.deleted or (not draft.text.strip() and not bool(draft.blocks)):
                    raise ApiError("no_text")
                if not draft.channel and not draft.users:
                    raise ApiError("invalid_arguments")
                await compose_drafts.validate_target(session, user, data)
                if draft.message_link is not None:
                    if draft.users or not draft.channel or draft.name.strip():
                        raise ApiError("invalid_arguments")
                    target = await session.get(Channel, draft.channel)
                    member = await session.get(Member, (draft.channel, user.id))
                    if target is None or member is None:
                        raise ApiError("channel_not_found")
                    if target.kind not in ("channel", "im"):
                        raise ApiError("invalid_channel_type")
                channel_id = draft.channel
                if draft.users:
                    opened = await conversations_open(
                        session, user, {"users": ",".join(draft.users)}, commit=False
                    )
                    channel_id = opened["channel"]["id"]
                group_name = None
                if draft.name.strip():
                    group_name = await locked_group(
                        session,
                        user,
                        channel_id,
                        draft.name,
                        draft.expected_name,
                        only_if_empty=True,
                    )
                message_args: dict[str, Any] = {"channel": channel_id}
                if bool(draft.blocks):
                    message_args["blocks"] = draft.blocks
                else:
                    message_args["text"] = draft.text
                    if draft.blocks is not None:
                        message_args["blocks"] = draft.blocks
                if draft.thread_ts and draft.channel == channel_id:
                    message_args["thread_ts"] = draft.thread_ts
                link, snapshot = (None, None)
                if draft.message_link is not None:
                    await lock_channels(
                        session, {channel_id, draft.message_link["source_channel"]}
                    )
                    link, snapshot = await resolve_delivery_link(
                        session, user, draft.message_link
                    )
                result = await chat_post_message(
                    session,
                    user,
                    message_args,
                    commit=False,
                    trusted_snapshot=snapshot,
                    trusted_message_link=link,
                    display=True,
                )
                if group_name is not None:
                    await update_group_name(session, user, *group_name)
                draft.text = ""
                draft.blocks = None
                draft.message_link = None
                draft.deleted = True
                draft.revision += 1
                session.add(draft)
                await session.commit()
                return await project_private_payload(
                    session,
                    user,
                    {
                        "ok": True,
                        **result,
                        "draft": compose_drafts.projection(draft.id, draft),
                    },
                )
            except ApiError as exc:
                result = await project_private_payload(
                    session, user, {"ok": False, "error": exc.code, **exc.fields}
                )
                await session.rollback()
                return result

    @app.api_route("/ui/draft", methods=["GET", "POST"])
    @app.post("/ui/draft-send")
    @app.get("/ui/drafts")
    async def drafts(request: Request) -> dict[str, object]:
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
                if request.url.path == "/ui/drafts":
                    return {"ok": True, "drafts": await list_drafts(session, user)}
                if request.method == "GET":
                    return {
                        "ok": True,
                        "draft": await get_draft(
                            session, user, dict(request.query_params)
                        ),
                    }
                try:
                    body = await request.json()
                except ValueError:
                    raise ApiError("invalid_arguments") from None
                if not isinstance(body, dict):
                    raise ApiError("invalid_arguments")
                if request.url.path == "/ui/draft-send":
                    return {"ok": True, **await send_draft(session, user, body)}
                return {"ok": True, "draft": await save_draft(session, user, body)}
            except ApiError as exc:
                await session.rollback()
                return {"ok": False, "error": exc.code, **exc.fields}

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
                preferences=identity.preferences_of(user),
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
                # Code-point order: database collation would interleave "+1::…".
                emoji_names=sorted((await session.exec(select(Emoji.name))).all()),
                users=[
                    PublicUser.model_validate(item, from_attributes=True)
                    for item in users
                ],
                **await channel_prefs.sidebar_prefs(session, user),
            )

    @app.post("/ui/forward")
    async def forward(request: Request) -> dict[str, object]:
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
                if not isinstance(body, dict) or set(body) - {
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
                    from chatter.models import ScheduledMessage
                    from chatter.scheduled_ui import local_time, remember_custom_time
                    from chatter.scheduling import lock_clock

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
                source_id, dest_id = body.get("source_channel"), body.get("channel")
                if any(
                    not isinstance(value, str) or not value or "\0" in value
                    for value in (source_id, dest_id)
                ):
                    raise ApiError("invalid_arguments")
                validate_text(source_id, "invalid_arguments")
                validate_text(dest_id, "invalid_arguments")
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
                    from chatter.rich_text import validate_blocks
                    from chatter.scheduling import enqueue, pending_projection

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
                args = {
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

    @app.get("/ui/updates")
    @app.get("/ui/activity")
    @app.post("/ui/thread-mark")
    async def unread_views(request: Request) -> dict[str, object]:
        from chatter import unreads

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
                if request.url.path == "/ui/activity":
                    return {
                        "ok": True,
                        **await unreads.activity(
                            session,
                            user,
                            request.query_params.get("filter", "all"),
                            # B4 (AT3): Filters › "Cleared items".
                            include_cleared=request.query_params.get("cleared") == "1",
                        ),
                    }
                if request.url.path == "/ui/thread-mark":
                    try:
                        body = await request.json()
                    except ValueError:
                        raise ApiError("invalid_arguments") from None
                    if not isinstance(body, dict):
                        raise ApiError("invalid_arguments")
                    return {
                        "ok": True,
                        **await unreads.mark_thread(session, user, body),
                    }
                # Polled by every open client: cheap per-conversation state.
                return {
                    "ok": True,
                    "channels": await unreads.read_states(session, user),
                    "activity_unread": (await unreads.activity(session, user))[
                        "unread_count"
                    ],
                }
            except ApiError as exc:
                await session.rollback()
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
