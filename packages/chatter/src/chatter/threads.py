"""The Threads view, thread subscriptions and reply broadcasts.

Private UI routes (like Slack's client-only ``subscriptions.thread.*``):
``GET/POST /ui/thread-subscription`` and ``GET /ui/threads``.
"""

from typing import Any

from fastapi import FastAPI, Request
from sqlalchemy import func, tuple_
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from chatter.arguments import require
from chatter.drafts import send_draft
from chatter.message_view import message_objects
from chatter.messages import mutation_target
from chatter.models import Member, Message, ReadMarker, ThreadSubscription, User
from chatter.thread_follows import following, implicit_follows, set_following
from chatter.ui_auth import current_user, json_body
from chatter.unreads import format_ts, member_channel, parse_ts, set_marker
from chatter.wire import ApiError, make_ts


async def _thread_root(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> tuple[str, int]:
    channel = await member_channel(session, user, args)
    ts = parse_ts(require(args, "thread_ts"))
    message = await session.get(Message, (channel.id, ts))
    if message is None or message.subtype is not None:
        raise ApiError("thread_not_found")
    return (
        channel.id,
        message.thread_ts if message.thread_ts is not None else message.ts,
    )


async def mark_unread(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    """Thread "Mark unread": the thread read boundary moves to just before ts."""

    channel_id, root = await _thread_root(session, user, args)
    ts = parse_ts(require(args, "ts"))
    message = await session.get(Message, (channel_id, ts))
    if message is None or (message.ts != root and message.thread_ts != root):
        raise ApiError("message_not_found")
    await set_marker(session, user.id, channel_id, ts - 1, thread_ts=root)
    await session.commit()
    return {"last_read": format_ts(ts - 1)}


async def subscription(
    session: AsyncSession, user: User, args: dict[str, Any], *, write: bool
) -> dict[str, Any]:
    channel_id, root = await _thread_root(session, user, args)
    if write:
        value = args.get("following")
        if not isinstance(value, bool):
            raise ApiError("invalid_arguments")
        await set_following(session, user.id, channel_id, root, value)
        await session.commit()
    return {
        "channel": channel_id,
        "thread_ts": make_ts(root, None),
        "following": await following(session, user, channel_id, root),
    }


async def followed_threads(
    session: AsyncSession, user: User, limit: int = 50, preview: int = 3
) -> dict[str, Any]:
    """Followed threads with replies, newest reply first, with unread state."""

    keys = await implicit_follows(session, user)
    explicit = (
        await session.exec(
            select(ThreadSubscription).where(
                ThreadSubscription.user_id == user.id,
                col(ThreadSubscription.channel_id).in_(
                    select(Member.channel_id).where(Member.user_id == user.id)
                ),
            )
        )
    ).all()
    for choice in explicit:
        key = (choice.channel_id, choice.thread_ts)
        if choice.following:
            keys.add(key)
        else:
            keys.discard(key)
    if not keys:
        return {"threads": [], "unread_threads": 0}
    root = func.coalesce(Message.thread_ts, Message.ts)
    rows = (
        await session.exec(
            select(Message)
            .where(
                tuple_(col(Message.channel_id), root).in_(sorted(keys)),
                col(Message.subtype).is_(None),
            )
            .order_by(col(Message.ts))
        )
    ).all()
    grouped: dict[tuple[str, int], list[Message]] = {}
    for row in rows:
        grouped.setdefault((row.channel_id, row.thread_ts or row.ts), []).append(row)
    markers = {
        (marker.channel_id, marker.thread_ts): marker.last_read
        for marker in (
            await session.exec(
                select(ReadMarker).where(
                    ReadMarker.user_id == user.id, ReadMarker.thread_ts != 0
                )
            )
        ).all()
    }
    threads = []
    for (channel_id, root_ts), messages in grouped.items():
        parent = next((item for item in messages if item.ts == root_ts), None)
        replies = [item for item in messages if item.ts != root_ts and not item.deleted]
        if parent is None or not replies:
            continue
        own = [item.ts for item in messages if item.user_id == user.id]
        boundary = markers.get((channel_id, root_ts), max(own, default=0))
        unread = [
            item for item in replies if item.ts > boundary and item.user_id != user.id
        ]
        threads.append((replies[-1].ts, channel_id, parent, replies, unread, boundary))
    threads.sort(key=lambda item: item[0], reverse=True)
    result = []
    for latest, channel_id, parent, replies, unread, boundary in threads[:limit]:
        shown = replies[-preview:]
        objects = await message_objects(
            session, channel_id, [parent, *shown], display=True, viewer=user
        )
        for item in objects[1:]:
            item["thread_ts"] = make_ts(parent.ts, None)
        result.append(
            {
                "channel": channel_id,
                "thread_ts": make_ts(parent.ts, None),
                "root": objects[0],
                "replies": objects[1:],
                "reply_count": len(replies),
                "latest_reply": make_ts(latest, None),
                "last_read": make_ts(boundary, None)
                if boundary
                else "0000000000.000000",
                "unread_count": len(unread),
            }
        )
    return {
        "threads": result,
        "unread_threads": sum(1 for item in result if item["unread_count"]),
    }


async def send_broadcast_draft(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    """Send a thread draft with "Also send to #channel" (reply_broadcast).

    Wraps the draft send (owned by drafts.py) and then flags the new reply.
    """

    if not args.get("thread_ts"):
        raise ApiError("invalid_arguments")
    result = await send_draft(session, user, args)
    message = await session.get(Message, (result["channel"], parse_ts(result["ts"])))
    assert message is not None
    message.broadcast = True
    session.add(message)
    await session.commit()
    result["message"] = (
        await message_objects(
            session, message.channel_id, [message], display=True, viewer=user
        )
    )[0]
    return result


async def set_reply_broadcast(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    """ "Send reply to this channel" / "Remove reply from channel…".

    Toggles the channel copy of an existing own thread reply (Slack's
    ``thread_broadcast``); the reply itself always stays in its thread.
    """

    value = args.get("broadcast")
    if not isinstance(value, bool):
        raise ApiError("invalid_arguments")
    channel, message = await mutation_target(session, user, args, "update")
    if message.thread_ts is None or message.thread_ts == message.ts:
        raise ApiError("not_a_thread_reply")
    message.broadcast = value
    session.add(message)
    await session.commit()
    return {
        "channel": channel.id,
        "message": (
            await message_objects(
                session, channel.id, [message], display=True, viewer=user
            )
        )[0],
    }


def register_ui_routes(app: FastAPI) -> None:
    @app.get("/ui/threads")
    @app.post("/ui/thread-unread")
    @app.post("/ui/draft-send-broadcast")
    @app.post("/ui/reply-broadcast")
    @app.get("/ui/thread-subscription")
    @app.post("/ui/thread-subscription")
    async def threads(request: Request) -> dict[str, object]:
        async with app.state.sessions() as session:
            user = await current_user(request, session)
            try:
                if request.url.path == "/ui/threads":
                    return {"ok": True, **await followed_threads(session, user)}
                if request.method == "POST":
                    body = await json_body(request)
                    if request.url.path == "/ui/draft-send-broadcast":
                        return {
                            "ok": True,
                            **await send_broadcast_draft(session, user, body),
                        }
                    if request.url.path == "/ui/reply-broadcast":
                        return {
                            "ok": True,
                            **await set_reply_broadcast(session, user, body),
                        }
                    if request.url.path == "/ui/thread-unread":
                        return {"ok": True, **await mark_unread(session, user, body)}
                    return {
                        "ok": True,
                        **await subscription(session, user, body, write=True),
                    }
                return {
                    "ok": True,
                    **await subscription(
                        session, user, dict(request.query_params), write=False
                    ),
                }
            except ApiError as exc:
                await session.rollback()
                return {"ok": False, "error": exc.code, **exc.fields}
