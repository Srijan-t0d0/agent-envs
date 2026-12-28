"""Private, revisioned drafts for existing conversations."""

from typing import Any

from fastapi import FastAPI, Request
from sqlalchemy import func
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from chatter.arguments import timestamp_value
from chatter.channel_access import require_channel
from chatter.clock import world_us
from chatter.file_store import pending_files
from chatter.messages import chat_post_message
from chatter.models import Channel, ComposeDraft, Draft, Member, Message, User
from chatter.rich_text import validate_blocks
from chatter.ui_auth import current_user, json_body
from chatter.wire import ApiError, make_ts


def projection(channel: str, thread_ts: str, draft: Draft | None) -> dict[str, Any]:
    return {
        "channel": channel,
        "thread_ts": thread_ts,
        "text": draft.text if draft else "",
        "blocks": draft.blocks if draft else None,
        "revision": draft.revision if draft else 0,
        "updated_us": draft.updated_us if draft else 0,
    }


async def stamp(session: AsyncSession, user: User) -> int:
    """Return a world-clock edit time newer than every other draft of this user.

    The world clock can stay frozen, so ties advance by one microsecond to keep
    Drafts ordered by the most recent content save.
    """
    now = await world_us(session)
    latest = 0
    for model in (Draft, ComposeDraft):
        value = (
            await session.exec(
                select(func.max(model.updated_us)).where(model.user_id == user.id)
            )
        ).one()
        latest = max(latest, value or 0)
    return max(now, latest + 1)


async def target(
    session: AsyncSession,
    user: User,
    args: dict[str, Any],
    *,
    lock: bool = False,
    recover: bool = False,
) -> tuple[str, str]:
    channel = await require_channel(session, user, args, "not_in_channel", lock=lock)
    if channel.is_archived:
        raise ApiError("is_archived")
    thread = args.get("thread_ts", "")
    if not isinstance(thread, str):
        raise ApiError("invalid_arguments")
    if thread:
        timestamp = timestamp_value(thread, "invalid_arguments")
        parent = await session.get(Message, (channel.id, timestamp))
        if parent is None or parent.thread_ts is not None or parent.subtype is not None:
            raise ApiError("thread_not_found")
        if parent.deleted:
            reply = (
                await session.exec(
                    select(Message.ts)
                    .where(
                        Message.channel_id == channel.id,
                        Message.thread_ts == timestamp,
                        ~col(Message.deleted),
                    )
                    .limit(1)
                )
            ).first()
            if reply is None and not (
                recover
                and await session.get(
                    Draft, (user.id, channel.id, make_ts(timestamp, None))
                )
                is not None
            ):
                raise ApiError("thread_not_found")
        thread = make_ts(timestamp, None)
    return channel.id, thread


async def get_draft(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    channel, thread = await target(session, user, args, recover=True)
    draft = await session.get(Draft, (user.id, channel, thread))
    return projection(channel, thread, draft)


async def list_drafts(session: AsyncSession, user: User) -> list[dict[str, Any]]:
    rows = (
        await session.exec(
            select(Draft)
            .join(Channel, col(Channel.id) == col(Draft.channel_id))
            .join(
                Member,
                (col(Member.channel_id) == col(Draft.channel_id))
                & (col(Member.user_id) == col(Draft.user_id)),
            )
            .where(Draft.user_id == user.id, ~col(Channel.is_archived))
            .order_by(col(Draft.updated_us).desc(), Draft.channel_id, Draft.thread_ts)
        )
    ).all()
    return [
        projection(row.channel_id, row.thread_ts, row)
        for row in rows
        if row.text or bool(row.blocks)
    ]


def validate_draft(
    args: dict[str, Any],
) -> tuple[str, int, list[dict[str, Any]] | None]:
    text, revision = args.get("text"), args.get("revision")
    if (
        not isinstance(text, str)
        or len(text) > 40000
        or any(c == "\0" or 0xD800 <= ord(c) <= 0xDFFF for c in text)
        or type(revision) is not int
        or revision < 0
    ):
        raise ApiError("invalid_arguments")
    return text, revision, validate_blocks(args.get("blocks"))


async def save_draft(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    text, revision, blocks = validate_draft(args)
    channel, thread = await target(
        session, user, args, lock=True, recover=not text and not bool(blocks)
    )
    draft = await session.get(Draft, (user.id, channel, thread))
    current = projection(channel, thread, draft)
    if revision != current["revision"]:
        raise ApiError("draft_conflict", draft=current)
    if draft is None:
        draft = Draft(user_id=user.id, channel_id=channel, thread_ts=thread)
    draft.text = text
    draft.blocks = blocks
    draft.revision += 1
    draft.updated_us = await stamp(session, user)
    session.add(draft)
    await session.commit()
    return projection(channel, thread, draft)


async def send_draft(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    text, revision, blocks = validate_draft(args)
    file_ids = args.get("file_ids")
    if not text and not bool(blocks) and not file_ids:
        raise ApiError("no_text")
    channel, thread = await target(session, user, args, lock=True)
    draft = await session.get(Draft, (user.id, channel, thread))
    current = projection(channel, thread, draft)
    if (
        revision != current["revision"]
        or text != current["text"]
        or blocks != current["blocks"]
    ):
        raise ApiError("draft_conflict", draft=current)
    files = None
    if file_ids:
        files = await pending_files(session, user, file_ids)
        if draft is None:
            draft = Draft(user_id=user.id, channel_id=channel, thread_ts=thread)
    assert draft is not None
    message_args: dict[str, Any] = {"channel": channel}
    if bool(blocks):
        message_args["blocks"] = blocks
    else:
        message_args["text"] = text
        if blocks is not None:
            message_args["blocks"] = blocks
    if thread:
        message_args["thread_ts"] = thread
    message = await chat_post_message(
        session,
        user,
        message_args,
        commit=False,
        display=True,
        trusted_files=files,
    )
    draft.text = ""
    draft.blocks = None
    draft.revision += 1
    session.add(draft)
    await session.commit()
    return {**message, "draft": projection(channel, thread, draft)}


def register_ui_routes(app: FastAPI) -> None:
    @app.api_route("/ui/draft", methods=["GET", "POST"])
    @app.post("/ui/draft-send")
    @app.get("/ui/drafts")
    async def drafts(request: Request) -> dict[str, object]:
        async with app.state.sessions() as session:
            user = await current_user(request, session)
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
                body = await json_body(request)
                if request.url.path == "/ui/draft-send":
                    return {"ok": True, **await send_draft(session, user, body)}
                return {"ok": True, "draft": await save_draft(session, user, body)}
            except ApiError as exc:
                await session.rollback()
                return {"ok": False, "error": exc.code, **exc.fields}
