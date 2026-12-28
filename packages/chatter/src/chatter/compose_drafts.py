"""Private revisioned drafts for messages without an existing conversation."""

import unicodedata
import uuid
from typing import Any

from fastapi import FastAPI, Request
from sqlalchemy import func
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from chatter.conversations import conversations_open
from chatter.drafts import stamp
from chatter.forwarding import (
    cached_link_projection,
    lock_channels,
    project_private_payload,
    resolve_delivery_link,
    sync_existing_link_body,
)
from chatter.group_names import locked_group, update_group_name
from chatter.messages import chat_post_message
from chatter.models import Channel, ComposeDraft, Member, ScheduledMessage, User
from chatter.rich_text import validate_blocks
from chatter.ui_auth import current_user, json_body
from chatter.wire import ApiError, make_ts


def draft_id(value: Any) -> str:
    if not isinstance(value, str):
        raise ApiError("invalid_arguments")
    try:
        return str(uuid.UUID(value))
    except ValueError:
        raise ApiError("invalid_arguments") from None


def projection(id: str, draft: ComposeDraft | None) -> dict[str, Any]:
    return {
        "id": id,
        "users": draft.users if draft else [],
        "channel": draft.channel if draft else "",
        "name": draft.name if draft else "",
        "expected_name": draft.expected_name if draft else "",
        "text": draft.text if draft else "",
        "blocks": draft.blocks if draft else None,
        "revision": draft.revision if draft else 0,
        "deleted": draft.deleted if draft else False,
        "scheduled_id": draft.scheduled_id if draft else None,
        "scheduled_revision": draft.scheduled_revision if draft else None,
        "thread_ts": draft.thread_ts if draft else "",
        "message_link": cached_link_projection(draft.message_link) if draft else None,
        "updated_us": draft.updated_us if draft else 0,
    }


def finish_after_delivery(draft: ComposeDraft, row: ScheduledMessage) -> None:
    """Consume an unchanged edit or preserve a changed one as an ordinary draft."""
    thread = make_ts(row.thread_ts, None) if row.thread_ts is not None else ""
    unchanged = (
        not draft.users
        and draft.channel == row.channel_id
        and not draft.name
        and not draft.expected_name
        and draft.thread_ts == thread
        and draft.text == (row.author_text if row.author_text is not None else row.text)
        and draft.blocks == row.blocks
        and draft.message_link == row.message_link
    )
    if draft.deleted or unchanged:
        draft.text = ""
        draft.blocks = None
        draft.deleted = True
        draft.thread_ts = ""
        draft.message_link = None
    draft.scheduled_id = None
    draft.scheduled_revision = None
    draft.revision += 1


def validate(args: dict[str, Any], user: User) -> dict[str, Any]:
    if args.get("message_link") is not None or "forward_snapshot" in args:
        raise ApiError("invalid_arguments")
    if "remove_link_preview" in args and type(args["remove_link_preview"]) is not bool:
        raise ApiError("invalid_arguments")
    id = draft_id(args.get("id"))
    users = args.get("users")
    channel, name, expected = (
        args.get(k) for k in ("channel", "name", "expected_name")
    )
    text, revision, deleted = (args.get(k) for k in ("text", "revision", "deleted"))
    blocks = validate_blocks(args.get("blocks"))
    if (
        not isinstance(users, list)
        or len(users) > 8
        or any(
            not isinstance(u, str)
            or not u
            or "," in u
            or "\0" in u
            or any(0xD800 <= ord(c) <= 0xDFFF for c in u)
            for u in users
        )
        or len(set(users)) != len(users)
        or not isinstance(channel, str)
        or any(c == "\0" or 0xD800 <= ord(c) <= 0xDFFF for c in channel)
        or bool(channel and users)
        or any(
            not isinstance(n, str)
            or len(n) > 80
            or any(unicodedata.category(c) in {"Cc", "Cs"} for c in n)
            for n in (name, expected)
        )
        or not isinstance(text, str)
        or len(text) > 40000
        or any(c == "\0" or 0xD800 <= ord(c) <= 0xDFFF for c in text)
        or type(revision) is not int
        or revision < 0
        or revision >= 9223372036854775807
        or type(deleted) is not bool
        or (deleted and (bool(text) or blocks is not None))
    ):
        raise ApiError("invalid_arguments")
    return {
        "id": id,
        "users": users,
        "channel": channel,
        "name": name,
        "expected_name": expected,
        "text": text,
        "blocks": blocks,
        "revision": revision,
        "deleted": deleted,
    }


async def validate_target(
    session: AsyncSession, user: User, data: dict[str, Any]
) -> None:
    for uid in data["users"]:
        recipient = await session.get(User, uid)
        if recipient is None:
            raise ApiError("user_not_found")
        if recipient.deleted:
            raise ApiError("user_disabled")
    if data["channel"]:
        channel = await session.get(Channel, data["channel"])
        if (
            channel is None
            or (
                channel.is_private
                and await session.get(Member, (channel.id, user.id)) is None
            )
            or (
                channel.kind != "channel"
                and await session.get(Member, (channel.id, user.id)) is None
            )
        ):
            raise ApiError("channel_not_found")
        if channel.is_archived:
            raise ApiError("is_archived")


async def locked(session: AsyncSession, user: User, id: str) -> ComposeDraft | None:
    await session.exec(
        select(
            func.pg_advisory_xact_lock(
                func.hashtextextended("compose:" + user.id + ":" + id, 0)
            )
        )
    )
    return await session.get(ComposeDraft, (user.id, id), populate_existing=True)


async def get_draft(session: AsyncSession, user: User, id: Any) -> dict[str, Any]:
    id = draft_id(id)
    return projection(id, await session.get(ComposeDraft, (user.id, id)))


async def list_drafts(session: AsyncSession, user: User) -> list[dict[str, Any]]:
    rows = (
        await session.exec(
            select(ComposeDraft)
            .where(
                ComposeDraft.user_id == user.id,
                ~col(ComposeDraft.deleted),
                col(ComposeDraft.scheduled_id).is_(None),
            )
            .order_by(col(ComposeDraft.updated_us).desc(), ComposeDraft.id)
        )
    ).all()
    return [projection(row.id, row) for row in rows if row.text or bool(row.blocks)]


async def save_draft(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    data = validate(args, user)
    draft = await locked(session, user, data["id"])
    current = projection(data["id"], draft)
    if data["revision"] != current["revision"]:
        raise ApiError("draft_conflict", draft=current)
    if (data["text"] or data["blocks"]) and not data["deleted"]:
        await validate_target(session, user, data)
    if draft is None:
        draft = ComposeDraft(user_id=user.id, id=data["id"])
    if draft.channel != data["channel"] or draft.users != data["users"]:
        draft.thread_ts = ""
    for key in (
        "users",
        "channel",
        "name",
        "expected_name",
        "text",
        "blocks",
        "deleted",
    ):
        setattr(draft, key, data[key])
    draft.message_link = sync_existing_link_body(
        draft.message_link,
        draft.text,
        draft.blocks,
        remove_link_preview=args.get("remove_link_preview") is True,
    )
    draft.revision += 1
    draft.updated_us = await stamp(session, user)
    session.add(draft)
    await session.commit()
    return projection(draft.id, draft)


def register_ui_routes(app: FastAPI) -> None:
    @app.api_route("/ui/compose-draft", methods=["GET", "POST"])
    @app.post("/ui/compose-send")
    @app.get("/ui/compose-drafts")
    async def compose(request: Request) -> dict[str, object]:
        async with app.state.sessions() as session:
            user = await current_user(request, session)
            try:
                if request.url.path == "/ui/compose-drafts":
                    return await project_private_payload(
                        session,
                        user,
                        {
                            "ok": True,
                            "drafts": await list_drafts(session, user),
                        },
                    )
                if request.method == "GET":
                    return await project_private_payload(
                        session,
                        user,
                        {
                            "ok": True,
                            "draft": await get_draft(
                                session, user, request.query_params.get("id")
                            ),
                        },
                    )
                body = await json_body(request)
                if request.url.path != "/ui/compose-send":
                    return await project_private_payload(
                        session,
                        user,
                        {
                            "ok": True,
                            "draft": await save_draft(session, user, body),
                        },
                    )
                if "remove_link_preview" in body:
                    raise ApiError("invalid_arguments")
                data = validate(body, user)
                draft = await locked(session, user, data["id"])
                current = projection(data["id"], draft)
                if draft is not None and draft.scheduled_id is not None:
                    raise ApiError("draft_conflict", draft=current)
                if draft is None or any(data[key] != current[key] for key in data):
                    raise ApiError("draft_conflict", draft=current)
                if draft.deleted or (not draft.text.strip() and not bool(draft.blocks)):
                    raise ApiError("no_text")
                if not draft.channel and not draft.users:
                    raise ApiError("invalid_arguments")
                await validate_target(session, user, data)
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
                        "draft": projection(draft.id, draft),
                    },
                )
            except ApiError as exc:
                result = await project_private_payload(
                    session, user, {"ok": False, "error": exc.code, **exc.fields}
                )
                await session.rollback()
                return result
