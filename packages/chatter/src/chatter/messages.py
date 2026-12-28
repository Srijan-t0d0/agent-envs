"""Read, post, edit and delete messages."""

import copy
from typing import Any

from fastapi import FastAPI, Request
from sqlalchemy import delete
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from chatter.arguments import (
    page_cursor,
    page_limit,
    require,
    timestamp_value,
    validate_text,
)
from chatter.channel_access import require_channel
from chatter.channel_events import next_message_ts
from chatter.clock import world_us
from chatter.file_store import delete_rows, share
from chatter.forwarding import sync_existing_link_body
from chatter.message_view import ephemeral_objects, message_objects
from chatter.models import (
    Channel,
    File,
    ForwardSnapshot,
    Message,
    MessageLink,
    Reaction,
    User,
)
from chatter.rich_text import fallback, validate_blocks
from chatter.thread_follows import auto_follow
from chatter.ui_auth import current_user
from chatter.unreads import set_marker
from chatter.wire import ApiError, decode_cursor, encode_cursor, make_ts, ts_key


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
        timestamp = timestamp_value(decode_cursor(cursor), "invalid_cursor")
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


async def validate_post_message(
    session: AsyncSession,
    user: User,
    args: dict[str, Any],
    *,
    trusted_snapshot: ForwardSnapshot | None = None,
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
    trusted_snapshot: ForwardSnapshot | None = None,
    trusted_message_link: MessageLink | None = None,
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
    # Slack accepts booleans and "true"/"1" strings.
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
        await auto_follow(session, channel.id, parent_ts, user.id, body)
    if trusted_files:
        share(trusted_files, channel.id, message.ts, parent_ts)
        for row in trusted_files:
            session.add(row)
        await session.flush()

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
    now = await world_us(session)
    previous = max(message.ts, message.edited_ts or 0)
    message.edited_ts = timestamp_value(
        make_ts(now, make_ts(previous, None)), "invalid_arguments"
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


def register_ui_routes(app: FastAPI) -> None:
    @app.get("/ui/history")
    @app.get("/ui/replies")
    async def display_messages(request: Request) -> dict[str, object]:
        async with app.state.sessions() as session:
            user = await current_user(request, session)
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
