"""Transactional scheduled-message core; time comes only from the world clock."""

import base64
import binascii
import re
from typing import Any
from uuid import UUID, uuid4

from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from chatter.arguments import page_cursor, page_limit, require, validate_text
from chatter.conversations import chat_post_message, validate_post_message
from chatter.forwarding import (
    cached_link_projection,
    lock_channels,
    resolve_delivery_link,
)
from chatter.models import Channel, Member, ScheduledMessage, User, WorldMeta
from chatter.wire import ApiError, make_ts


def integer(value: Any, error: str) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        raise ApiError(error)
    if isinstance(value, str) and re.fullmatch(r"[0-9]+", value) is None:
        raise ApiError(error)
    try:
        result = int(value)
    except ValueError as exc:
        raise ApiError(error) from exc
    if result < 0 or result > 2**63 - 1:
        raise ApiError(error)
    return result


async def lock_clock(session: AsyncSession) -> WorldMeta:
    """Acquire first, before any channel, draft, or scheduled-row locks."""
    clock = (
        await session.exec(
            select(WorldMeta)
            .where(WorldMeta.key == "clock_us")
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).one()
    return clock


def pending_projection(row: ScheduledMessage) -> dict[str, Any]:
    """Private UI projection: excludes token identity and internal errors."""
    return {
        "id": row.id,
        "scheduled_message_id": row.scheduled_message_id,
        "user_id": row.user_id,
        "channel_id": row.channel_id,
        "thread_ts": make_ts(row.thread_ts, None)
        if row.thread_ts is not None
        else None,
        "text": row.text,
        "blocks": row.blocks,
        "author_text": row.author_text,
        "post_at": row.post_at,
        "date_created": row.date_created,
        "revision": row.revision,
        "status": row.status,
        "message_link": cached_link_projection(row.message_link),
    }


async def validate_schedule_time(
    session: AsyncSession,
    channel_id: str,
    post_at: int,
    now_us: int,
    *,
    exclude_id: str | None = None,
) -> None:
    if post_at * 1_000_000 <= now_us:
        raise ApiError("time_in_past")
    if post_at * 1_000_000 > min(2**63 - 1, now_us + 120 * 86400 * 1_000_000):
        raise ApiError("time_too_far")
    query = select(ScheduledMessage.post_at).where(
        ScheduledMessage.channel_id == channel_id,
        ScheduledMessage.status == "pending",
        ScheduledMessage.post_at > now_us // 1_000_000,
        ScheduledMessage.post_at > post_at - 300,
        ScheduledMessage.post_at < post_at + 300,
    )
    if exclude_id is not None:
        query = query.where(ScheduledMessage.id != exclude_id)
    times = list((await session.exec(query)).all())
    times.append(post_at)
    times.sort()
    for index in range(len(times) - 30):
        if times[index + 30] - times[index] < 300:
            raise ApiError("restricted_too_many")


async def enqueue(
    session: AsyncSession,
    user: User,
    args: dict[str, Any],
    *,
    origin: str,
    private_id: str | None = None,
    author_text: str | None = None,
    trusted_message_link: dict[str, Any] | None = None,
    require_new_id: bool = False,
    commit: bool = False,
) -> ScheduledMessage:
    """Lock clock first; caller owns transaction unless commit=True.

    Acquire the clock before other locks. Callers that already locked the clock
    may then acquire their established draft mutex before calling enqueue.
    API origin uses only authenticated session.info; helper arguments are trusted.
    """
    if origin not in ("api", "ui"):
        raise ValueError("invalid origin")
    if user.deleted:
        raise ApiError("account_inactive")
    fingerprint = (
        session.info.get("scheduling_token_fingerprint") if origin == "api" else None
    )
    if origin == "api" and not fingerprint:
        raise ApiError("invalid_auth")
    if private_id is not None:
        private_id = str(UUID(private_id))
    if author_text is not None:
        validate_text(author_text, "invalid_arguments")
    post_at = integer(require(args, "post_at"), "invalid_time")
    clock = await lock_clock(session)
    now_us = int(clock.value)
    if post_at * 1_000_000 <= now_us:
        raise ApiError("time_in_past")
    if post_at * 1_000_000 > min(2**63 - 1, now_us + 120 * 86400 * 1_000_000):
        raise ApiError("time_too_far")
    row = None
    if private_id is not None:
        row = (
            await session.exec(
                select(ScheduledMessage)
                .where(ScheduledMessage.id == private_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        ).first()
        if row is not None:
            if require_new_id:
                raise ApiError("invalid_arguments")
            if origin != "ui" or row.origin != "ui" or row.user_id != user.id:
                raise ApiError("invalid_arguments")
            if row.status == "pending":
                raise ApiError("scheduled_conflict", scheduled=pending_projection(row))
            if row.status not in ("cancelled", "sent", "failed"):
                raise ApiError("invalid_arguments")
    channel, body, blocks, thread_ts = await validate_post_message(session, user, args)
    await validate_schedule_time(session, channel.id, post_at, now_us)
    if row is None:
        row = ScheduledMessage(
            id=private_id or str(uuid4()),
            scheduled_message_id="Q" + uuid4().hex.upper(),
            user_id=user.id,
            channel_id=channel.id,
            text=body,
            post_at=post_at,
            date_created=now_us // 1_000_000,
            origin=origin,
            token_fingerprint=fingerprint,
        )
    else:
        row.revision += 1
        row.scheduled_message_id = "Q" + uuid4().hex.upper()
        row.channel_id, row.text, row.post_at = channel.id, body, post_at
        row.date_created, row.status, row.error, row.posted_ts = (
            now_us // 1_000_000,
            "pending",
            None,
            None,
        )
    row.thread_ts, row.blocks, row.author_text = thread_ts, blocks, author_text
    row.message_link = trusted_message_link
    session.add(row)
    if commit:
        await session.commit()
    else:
        await session.flush()
    return row


async def schedule_message(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    row = await enqueue(session, user, args, origin="api", commit=True)
    message: dict[str, Any] = {
        "type": "delayed_message",
        "text": row.text,
        "user": row.user_id,
    }
    if row.blocks is not None:
        message["blocks"] = row.blocks
    if row.thread_ts is not None:
        message["thread_ts"] = make_ts(row.thread_ts, None)
    return {
        "channel": row.channel_id,
        "scheduled_message_id": row.scheduled_message_id,
        "post_at": row.post_at,
        "message": message,
    }


def cursor_encode(row: ScheduledMessage) -> str:
    return base64.urlsafe_b64encode(f"{row.post_at}:{row.id}".encode()).decode()


def cursor_decode(cursor: str) -> tuple[int, str]:
    try:
        if re.fullmatch(r"[A-Za-z0-9_-]+={0,2}", cursor) is None:
            raise ValueError("cursor")
        value = base64.b64decode(cursor, altchars=b"-_", validate=True).decode()
        timestamp, ident = value.split(":", 1)
        parsed = integer(timestamp, "invalid_cursor")
        if str(UUID(ident)) != ident:
            raise ValueError("cursor")
        return parsed, ident
    except (ValueError, UnicodeError, binascii.Error) as exc:
        raise ApiError("invalid_cursor") from exc


async def list_scheduled(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    fingerprint = session.info.get("scheduling_token_fingerprint")
    if not fingerprint:
        raise ApiError("invalid_auth")
    query = select(ScheduledMessage).where(
        ScheduledMessage.user_id == user.id,
        ScheduledMessage.origin == "api",
        ScheduledMessage.token_fingerprint == fingerprint,
        ScheduledMessage.status == "pending",
    )
    if "channel" in args:
        channel_id = args["channel"]
        if not isinstance(channel_id, str) or not channel_id:
            raise ApiError("invalid_channel")
        validate_text(channel_id, "invalid_channel")
        channel = await session.get(Channel, channel_id)
        member = await session.get(Member, (channel_id, user.id))
        if channel is None or member is None:
            raise ApiError("invalid_channel")
        query = query.where(ScheduledMessage.channel_id == channel_id)
    oldest = integer(args["oldest"], "invalid_arguments") if "oldest" in args else None
    latest = integer(args["latest"], "invalid_arguments") if "latest" in args else None
    if oldest is not None and latest is not None and oldest >= latest:
        raise ApiError("invalid_arguments")
    if oldest is not None:
        query = query.where(ScheduledMessage.post_at >= oldest)
    if latest is not None:
        query = query.where(ScheduledMessage.post_at <= latest)
    cursor = page_cursor(args)
    if cursor:
        at, ident = cursor_decode(cursor)
        query = query.where(
            (col(ScheduledMessage.post_at) > at)
            | (
                (col(ScheduledMessage.post_at) == at)
                & (col(ScheduledMessage.id) >= ident)
            )
        )
    if "limit" in args and integer(args["limit"], "invalid_limit") == 0:
        raise ApiError("invalid_limit")
    limit = page_limit(args)
    rows = (
        await session.exec(
            query.order_by(col(ScheduledMessage.post_at), ScheduledMessage.id).limit(
                limit + 1
            )
        )
    ).all()
    return {
        "scheduled_messages": [
            {
                "id": row.scheduled_message_id,
                "channel_id": row.channel_id,
                "post_at": row.post_at,
                "date_created": row.date_created,
                "text": row.text,
            }
            for row in rows[:limit]
        ],
        "response_metadata": {
            "next_cursor": cursor_encode(rows[limit]) if len(rows) > limit else ""
        },
    }


async def delete_scheduled(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    channel = require(args, "channel")
    ident = require(args, "scheduled_message_id")
    fingerprint = session.info.get("scheduling_token_fingerprint")
    if not fingerprint:
        raise ApiError("invalid_auth")
    if not isinstance(channel, str) or not isinstance(ident, str):
        raise ApiError("invalid_scheduled_message_id")
    validate_text(channel, "invalid_scheduled_message_id")
    validate_text(ident, "invalid_scheduled_message_id")
    clock = await lock_clock(session)
    row = (
        await session.exec(
            select(ScheduledMessage)
            .where(
                ScheduledMessage.scheduled_message_id == ident,
                ScheduledMessage.channel_id == channel,
                ScheduledMessage.user_id == user.id,
                ScheduledMessage.origin == "api",
                ScheduledMessage.token_fingerprint == fingerprint,
                ScheduledMessage.status == "pending",
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).first()
    if row is None or row.post_at * 1_000_000 <= int(clock.value) + 60_000_000:
        raise ApiError("invalid_scheduled_message_id")
    row.status = "cancelled"
    row.text = ""
    row.blocks = None
    row.author_text = None
    row.message_link = None
    row.revision += 1
    await session.commit()
    return {}


async def advance_clock(
    session: AsyncSession, seconds: int, *, commit: bool = True
) -> None:
    """Atomically advance and drain; call before acquiring any other row locks."""
    delta = integer(seconds, "invalid_arguments")
    clock = await lock_clock(session)
    new_clock = int(clock.value) + delta * 1_000_000
    if new_clock > 2**63 - 1:
        raise ApiError("invalid_arguments")
    clock.value = str(new_clock)
    await session.flush()
    rows = (
        await session.exec(
            select(ScheduledMessage)
            .where(
                ScheduledMessage.status == "pending",
                ScheduledMessage.post_at <= new_clock // 1_000_000,
            )
            .order_by(col(ScheduledMessage.post_at), ScheduledMessage.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).all()
    # Compose mutexes must precede every channel lock, including across jobs.
    from chatter import compose_drafts

    for row in sorted(
        (row for row in rows if row.origin == "ui"),
        key=lambda row: (row.user_id, row.id),
    ):
        owner = await session.get(User, row.user_id, populate_existing=True)
        if owner is not None:
            await compose_drafts.locked(session, owner, row.id)
    channel_ids = {row.channel_id for row in rows}
    channel_ids.update(
        row.message_link["source_channel"]
        for row in rows
        if row.message_link is not None
    )
    await lock_channels(session, channel_ids)
    for row in rows:
        user = await session.get(User, row.user_id, populate_existing=True)
        draft = (
            await compose_drafts.locked(session, user, row.id)
            if user is not None and row.origin == "ui"
            else None
        )
        try:
            async with session.begin_nested():
                if user is None or user.deleted:
                    raise ApiError("account_inactive")
                args: dict[str, Any] = {"channel": row.channel_id, "text": row.text}
                if row.blocks is not None:
                    args["blocks"] = row.blocks
                if row.thread_ts is not None:
                    args["thread_ts"] = make_ts(row.thread_ts, None)
                link, snapshot = (None, None)
                if row.message_link is not None:
                    link, snapshot = await resolve_delivery_link(
                        session, user, row.message_link
                    )
                result = await chat_post_message(
                    session,
                    user,
                    args,
                    commit=False,
                    trusted_snapshot=snapshot,
                    trusted_message_link=link,
                )
                if draft is not None and draft.scheduled_id == row.id:
                    compose_drafts.finish_after_delivery(draft, row)
                row.posted_ts = int(result["ts"].replace(".", ""))
                row.status = "sent"
                row.text, row.blocks, row.author_text = "", None, None
                row.message_link = None
                row.revision += 1
                await session.flush()
        except ApiError as error:
            row.status = "failed"
            row.error = error.code
            row.revision += 1
            await session.flush()
    from chatter.saved import deliver_reminders

    await deliver_reminders(session, new_clock)
    from chatter.identity import expire_identity

    await expire_identity(session, new_clock)
    if commit:
        await session.commit()
