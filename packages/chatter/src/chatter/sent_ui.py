"""Bounded, membership-scoped Sent heads for the private UI."""

import base64
import binascii
import json
import re
from collections import defaultdict
from typing import Any

from sqlalchemy import and_, case, or_, tuple_
from sqlalchemy.orm import aliased
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from chatter.arguments import validate_text
from chatter.conversations import message_objects
from chatter.models import Member, Message, User
from chatter.wire import ApiError, make_ts


def _cursor(value: str | None) -> tuple[int, str, int] | None:
    if value is None or value == "":
        return None
    if not isinstance(value, str) or len(value) > 2048:
        raise ApiError("invalid_cursor")
    try:
        if re.fullmatch(r"[A-Za-z0-9_-]+={0,2}", value) is None:
            raise ValueError("cursor alphabet")
        decoded = base64.b64decode(value, altchars=b"-_", validate=True).decode()
        data = json.loads(decoded)
        if not isinstance(data, list) or len(data) != 4 or data[0] != "sent":
            raise ValueError("cursor shape")
        _, ts, channel, bucket = data
        if (
            type(ts) is not int
            or not 0 <= ts < 2**63
            or not isinstance(channel, str)
            or not channel
            or len(channel) > 512
            or type(bucket) is not int
            or not -1 <= bucket < 2**63
        ):
            raise ValueError("cursor values")
        validate_text(channel, "invalid_cursor")
        return ts, channel, bucket
    except (ValueError, UnicodeError, binascii.Error, RecursionError) as exc:
        raise ApiError("invalid_cursor") from exc


async def list_sent(
    session: AsyncSession, user_id: str, *, cursor: str | None = None, limit: int = 100
) -> dict[str, Any]:
    """Return every own ordinary message in joined channels, newest first.

    The opaque cursor resumes strictly after the last returned (ts, channel, bucket).
    It is not an authorization token and remains usable if that row disappears.
    """
    if type(limit) is not int or not 1 <= limit <= 999:
        raise ApiError("invalid_limit")
    after = _cursor(cursor)
    viewer = await session.get(User, user_id)
    if viewer is None:
        return {"messages": [], "next_cursor": ""}

    children = (
        select(Message.channel_id, Message.thread_ts)
        .where(col(Message.thread_ts).is_not(None), ~col(Message.deleted))
        .distinct()
        .subquery()
    )
    parent = aliased(Message)
    bucket = case(
        (col(Message.thread_ts).is_not(None), Message.thread_ts),
        (children.c.thread_ts.is_not(None), Message.ts),
        else_=-1,
    ).label("bucket")
    candidates = (
        select(Message.channel_id.label("channel"), Message.ts.label("ts"), bucket)
        .join(
            Member,
            and_(Member.channel_id == Message.channel_id, Member.user_id == user_id),
        )
        .outerjoin(
            parent,
            and_(
                parent.channel_id == Message.channel_id, parent.ts == Message.thread_ts
            ),
        )
        .outerjoin(
            children,
            and_(
                children.c.channel_id == Message.channel_id,
                children.c.thread_ts == Message.ts,
            ),
        )
        .where(
            Message.user_id == user_id,
            ~col(Message.deleted),
            col(Message.subtype).is_(None),
            or_(
                col(Message.thread_ts).is_(None),
                and_(parent.ts.is_not(None), parent.thread_ts.is_(None)),
            ),
        )
        .subquery()
    )
    ranked = candidates
    query = select(Message, ranked.c.bucket).join(
        ranked, and_(Message.channel_id == ranked.c.channel, Message.ts == ranked.c.ts)
    )
    if after is not None:
        query = query.where(
            tuple_(ranked.c.ts, ranked.c.channel, ranked.c.bucket) < tuple_(*after)
        )
    rows = list(
        (
            await session.exec(
                query.order_by(
                    ranked.c.ts.desc(), ranked.c.channel.desc(), ranked.c.bucket.desc()
                ).limit(limit + 1)
            )
        ).all()
    )
    page = rows[:limit]
    grouped: dict[str, list[Message]] = defaultdict(list)
    for message, _ in page:
        grouped[message.channel_id].append(message)
    projections = {}
    for channel, messages in grouped.items():
        projected = await message_objects(
            session, channel, messages, display=True, viewer=viewer
        )
        projections.update(
            {
                (channel, row.ts): dto
                for row, dto in zip(messages, projected, strict=True)
            }
        )
    result = [
        {
            "channel_id": message.channel_id,
            "thread_ts": make_ts(context, None) if context != -1 else None,
            "message": projections[(message.channel_id, message.ts)],
        }
        for message, context in page
    ]
    next_cursor = ""
    if len(rows) > limit:
        message, context = page[-1]
        payload = json.dumps(
            ["sent", message.ts, message.channel_id, context], separators=(",", ":")
        )
        next_cursor = base64.urlsafe_b64encode(payload.encode()).decode()
    return {"messages": result, "next_cursor": next_cursor}
