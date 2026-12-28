"""Per-user read markers, unread counts and the Activity feed."""

from typing import Any

from fastapi import FastAPI, Request
from sqlalchemy import and_, func, literal, or_, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import aliased
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from chatter.arguments import require, timestamp_value
from chatter.identity import keywords_of
from chatter.models import (
    ActivityMark,
    Channel,
    Member,
    Message,
    Reaction,
    ReadMarker,
    User,
)
from chatter.ui_auth import current_user, json_body
from chatter.wire import ApiError, make_ts


def format_ts(value: int) -> str:
    return make_ts(value, None) if value else "0000000000.000000"


async def set_marker(
    session: AsyncSession,
    user_id: str,
    channel_id: str,
    last_read: int,
    *,
    thread_ts: int = 0,
    forward_only: bool = False,
) -> None:
    statement = insert(ReadMarker).values(
        user_id=user_id, channel_id=channel_id, thread_ts=thread_ts, last_read=last_read
    )
    value = (
        func.greatest(ReadMarker.last_read, statement.excluded.last_read)  # pyright: ignore[reportAttributeAccessIssue]
        if forward_only
        else statement.excluded.last_read
    )
    await session.exec(  # pyright: ignore[reportCallIssue,reportArgumentType]
        statement.on_conflict_do_update(
            index_elements=["user_id", "channel_id", "thread_ts"],
            set_={"last_read": value},
        )
    )


def mention_of(user: User | str) -> Any:
    """An @mention of the user; given the User, their Channel keywords count too."""
    user_id = user if isinstance(user, str) else user.id
    tag = col(Message.text).contains(f"<@{user_id}>", autoescape=True)
    if isinstance(user, str):
        return tag

    keywords = [
        col(Message.text).icontains(k, autoescape=True) for k in keywords_of(user)
    ]
    return or_(tag, *keywords) if keywords else tag


def mentions_text(user: User, text: str) -> bool:
    """Python twin of mention_of(user) for one message's text."""

    lowered = text.lower()
    return f"<@{user.id}>" in text or any(k in lowered for k in keywords_of(user))


async def read_states(
    session: AsyncSession, user: User, channel_id: str | None = None
) -> dict[str, dict[str, Any]]:
    """Unread state for each conversation the user is a member of.

    Without a stored marker, the boundary defaults to the user's own latest
    root message, so seeded history the user already took part in is read.
    """
    own = aliased(Message)
    own_latest = (
        select(func.max(own.ts))
        .where(
            own.channel_id == Member.channel_id,
            own.user_id == user.id,
            col(own.thread_ts).is_(None),
        )
        .scalar_subquery()
    )
    last = func.coalesce(ReadMarker.last_read, own_latest, literal(0))
    unread = and_(
        col(Message.ts) > last,
        # Root messages, plus thread replies also sent to the channel
        # (subtype "thread_broadcast"), which Slack counts as channel unreads.
        or_(col(Message.thread_ts).is_(None), col(Message.broadcast)),
        ~col(Message.deleted),
        col(Message.subtype).is_(None),
        col(Message.user_id) != user.id,
    )
    # sqlmodel types select() for at most four columns; this one needs nine.
    query = (
        select(  # type: ignore[call-overload]
            Member.channel_id,
            Channel.kind,
            last,
            func.count(col(Message.ts)).filter(unread),
            func.count(col(Message.ts)).filter(and_(unread, mention_of(user))),
            func.max(Message.ts),
            func.max(Message.edited_ts),
            func.count(col(Message.ts)).filter(col(Message.deleted)),
            func.count(col(Message.ts)),
        )
        .select_from(Member)
        .join(Channel, col(Channel.id) == col(Member.channel_id))
        .outerjoin(
            ReadMarker,
            and_(
                col(ReadMarker.user_id) == col(Member.user_id),
                col(ReadMarker.channel_id) == col(Member.channel_id),
                col(ReadMarker.thread_ts) == 0,
            ),
        )
        .outerjoin(Message, col(Message.channel_id) == col(Member.channel_id))
        .where(Member.user_id == user.id)
        .group_by(col(Member.channel_id), col(Channel.kind), col(ReadMarker.last_read))
    )
    if channel_id is not None:
        query = query.where(Member.channel_id == channel_id)
    rows = (await session.exec(query)).all()
    reaction_query = (
        select(Reaction.channel_id, func.count())
        .join(Member, col(Member.channel_id) == col(Reaction.channel_id))
        .where(Member.user_id == user.id)
        .group_by(col(Reaction.channel_id))
    )
    reactions = dict((await session.exec(reaction_query)).all())
    states = {}
    for (
        cid,
        kind,
        last_read,
        unread_count,
        mentions,
        latest,
        edited,
        deleted,
        total,
    ) in rows:
        states[cid] = {
            "last_read": format_ts(last_read),
            "unread_count": unread_count,
            # Every unread direct message counts as a mention, as in Slack.
            "mention_count": unread_count if kind in ("im", "mpim") else mentions,
            # Real unread @mentions, DMs included, for muted-DM badges.
            "at_mention_count": mentions,
            "latest": format_ts(latest or 0),
            "signature": f"{latest or 0}:{edited or 0}:{deleted}:{total}:{reactions.get(cid, 0)}",
        }
    return states


async def member_channel(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> Channel:
    channel_id = require(args, "channel")
    if not isinstance(channel_id, str) or "\0" in channel_id:
        raise ApiError("channel_not_found")
    channel = await session.get(Channel, channel_id)
    member = await session.get(Member, (channel_id, user.id))
    if channel is None or (channel.is_private and member is None):
        raise ApiError("channel_not_found")
    if member is None:
        raise ApiError("not_in_channel")
    return channel


def parse_ts(value: Any) -> int:
    return timestamp_value(value, "invalid_timestamp")


async def conversations_mark(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    """Move the caller's read boundary to ts, backwards or forwards."""
    channel = await member_channel(session, user, args)
    ts = parse_ts(require(args, "ts"))
    await set_marker(session, user.id, channel.id, ts)
    await session.commit()
    return {}


async def mark_thread(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    """Mark a thread read up to its latest reply (UI only, like Slack's client)."""
    channel = await member_channel(session, user, args)
    root = parse_ts(require(args, "thread_ts"))
    latest = (
        await session.exec(
            select(func.max(Message.ts)).where(
                Message.channel_id == channel.id,
                or_(col(Message.thread_ts) == root, col(Message.ts) == root),
            )
        )
    ).one()
    if latest is None:
        raise ApiError("thread_not_found")
    await set_marker(
        session, user.id, channel.id, latest, thread_ts=root, forward_only=True
    )
    await session.commit()
    return {"last_read": format_ts(latest)}


ACTIVITY_KINDS = ("all", "mentions", "threads", "dms", "reactions")


async def reaction_watermark(session: AsyncSession, user: User) -> int:
    """Reactions up to this id count as read (set lazily on first look)."""
    row = await session.get(ActivityMark, (user.id, "reactions"))
    if row is None:
        latest = (await session.exec(select(func.max(Reaction.id)))).one() or 0
        row = ActivityMark(user_id=user.id, item="reactions", value=latest)
        session.add(row)
        await session.commit()
    return row.value


async def reaction_items(
    session: AsyncSession, user: User, limit: int
) -> list[dict[str, Any]]:
    """Others' reactions to the user's messages in member conversations."""
    member_channels = select(Member.channel_id).where(Member.user_id == user.id)
    rows = (
        await session.exec(
            select(Reaction, Message)
            .join(
                Message,
                and_(
                    col(Message.channel_id) == col(Reaction.channel_id),
                    col(Message.ts) == col(Reaction.message_ts),
                ),
            )
            .where(
                col(Reaction.channel_id).in_(member_channels),
                Message.user_id == user.id,
                Reaction.user_id != user.id,
                ~col(Message.deleted),
            )
            .order_by(col(Reaction.id).desc())
            .limit(limit)
        )
    ).all()
    watermark = await reaction_watermark(session, user)
    overrides = {
        mark.item: mark.value
        for mark in (
            await session.exec(
                select(ActivityMark).where(
                    ActivityMark.user_id == user.id,
                    col(ActivityMark.item).startswith("r:"),
                )
            )
        ).all()
    }
    items = []
    for reaction, message in rows:
        key = f"r:{reaction.id}"
        read = (
            overrides[key] == 1 if key in overrides else (reaction.id or 0) <= watermark
        )
        items.append(
            {
                "kind": "reaction",
                "channel": message.channel_id,
                "ts": make_ts(message.ts, None),
                "thread_ts": make_ts(message.thread_ts, None)
                if message.thread_ts
                else None,
                "user": reaction.user_id,
                "text": message.text,
                "reaction": reaction.name,
                "reaction_id": reaction.id,
                "unread": not read,
            }
        )
    return items


async def activity(
    session: AsyncSession,
    user: User,
    kind: str = "all",
    limit: int = 50,
    include_cleared: bool = False,
) -> dict[str, Any]:
    """Mentions, followed-thread replies, DMs and reactions to the user's messages.

    "all" is mentions + threads + reactions (DMs have their own tab and badge).
    """
    if kind not in ACTIVITY_KINDS:
        raise ApiError("invalid_arguments")
    member_channels = select(Member.channel_id).where(Member.user_id == user.id)
    mine = aliased(Message)
    participating = select(
        mine.channel_id, func.coalesce(mine.thread_ts, mine.ts)
    ).where(mine.user_id == user.id, ~col(mine.deleted))
    thread_reply = and_(
        col(Message.thread_ts).is_not(None),
        tuple_(col(Message.channel_id), col(Message.thread_ts)).in_(participating),
    )
    direct = select(Channel.id).where(col(Channel.kind).in_(("im", "mpim")))
    conditions = []
    if kind in ("all", "mentions"):
        conditions.append(mention_of(user))
    if kind in ("all", "threads"):
        conditions.append(thread_reply)
    if kind == "dms":
        conditions.append(
            and_(col(Message.channel_id).in_(direct), col(Message.thread_ts).is_(None))
        )
    rows = (
        (
            await session.exec(
                select(Message)
                .where(
                    col(Message.channel_id).in_(member_channels),
                    Message.user_id != user.id,
                    ~col(Message.deleted),
                    col(Message.subtype).is_(None),
                    or_(*conditions),
                )
                .order_by(col(Message.ts).desc())
                .limit(limit)
            )
        ).all()
        if conditions
        else []
    )
    states = await read_states(session, user)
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
    own_in_threads = {
        (channel, thread): latest
        for channel, thread, latest in (
            await session.exec(
                select(
                    Message.channel_id,
                    func.coalesce(Message.thread_ts, Message.ts),
                    func.max(Message.ts),
                )
                .where(Message.user_id == user.id)
                .group_by(
                    col(Message.channel_id),
                    func.coalesce(Message.thread_ts, Message.ts),
                )
            )
        ).all()
    }
    items = []
    for row in rows:
        if row.thread_ts is None:
            boundary = int(
                states.get(row.channel_id, {}).get("last_read", "0.0").replace(".", "")
            )
        else:
            key = (row.channel_id, row.thread_ts)
            boundary = markers.get(key, own_in_threads.get(key, 0))
        items.append(
            {
                "kind": "dm"
                if kind == "dms"
                else "mention"
                if mentions_text(user, row.text)
                else "thread_reply",
                "channel": row.channel_id,
                "ts": make_ts(row.ts, None),
                "thread_ts": make_ts(row.thread_ts, None) if row.thread_ts else None,
                "user": row.user_id,
                "text": row.text,
                "unread": row.ts > boundary,
            }
        )
    if kind in ("all", "reactions"):
        items += await reaction_items(session, user, limit)
        if kind == "all":  # The Reactions tab keeps newest-reaction-first order.
            items.sort(
                key=lambda item: (item["ts"], item["kind"] != "reaction"), reverse=True
            )
            items = items[:limit]
    items = await apply_cleared(session, user, items, include_cleared)
    return {
        "items": items,
        "unread_count": sum(
            1 for item in items if item["unread"] and not item.get("cleared")
        ),
    }


# Activity "Clear" state. ActivityMark rows "c:<channel>:<ts>" and
# "c:r:<reaction id>" clear one entry; "clear_before" hides entries at or
# before that message ts ("Clear all before…").


def clear_key(item: dict[str, Any]) -> str:
    if item.get("kind") == "reaction":
        return f"c:r:{item.get('reaction_id')}"
    return f"c:{item.get('channel')}:{parse_ts(item.get('ts'))}"


async def apply_cleared(
    session: AsyncSession, user: User, items: list[dict[str, Any]], include: bool
) -> list[dict[str, Any]]:
    marks = {
        mark.item: mark.value
        for mark in (
            await session.exec(
                select(ActivityMark).where(
                    ActivityMark.user_id == user.id,
                    or_(
                        col(ActivityMark.item).startswith("c:"),
                        col(ActivityMark.item) == "clear_before",
                    ),
                )
            )
        ).all()
    }
    before = marks.get("clear_before", 0)
    kept = []
    for item in items:
        cleared = clear_key(item) in marks or parse_ts(item["ts"]) <= before
        if cleared and not include:
            continue
        kept.append({**item, "cleared": cleared} if include else item)
    return kept


async def clear_activity(
    session: AsyncSession, user: User, body: dict[str, Any]
) -> dict[str, Any]:
    """Clear (or with ``cleared: false`` restore) entries, or clear all before ``before``."""
    if "before" in body:
        ts = parse_ts(body["before"])
        statement = insert(ActivityMark).values(
            user_id=user.id, item="clear_before", value=ts
        )
        await session.exec(  # pyright: ignore[reportCallIssue,reportArgumentType]
            statement.on_conflict_do_update(
                index_elements=["user_id", "item"],
                set_={
                    "value": func.greatest(ActivityMark.value, statement.excluded.value)
                },  # pyright: ignore[reportAttributeAccessIssue]
            )
        )
        await session.commit()
        return {}
    entries, cleared = body.get("items"), body.get("cleared", True)
    if not isinstance(entries, list) or not entries or not isinstance(cleared, bool):
        raise ApiError("invalid_arguments")
    for entry in entries:
        if not isinstance(entry, dict):
            raise ApiError("invalid_arguments")
        key = clear_key(entry)
        if cleared:
            statement = insert(ActivityMark).values(user_id=user.id, item=key, value=1)
            await session.exec(  # pyright: ignore[reportCallIssue,reportArgumentType]
                statement.on_conflict_do_nothing(index_elements=["user_id", "item"])
            )
        else:
            row = await session.get(ActivityMark, (user.id, key))
            if row is not None:
                await session.delete(row)
    await session.commit()
    return {"cleared": len(entries)}


async def mark_activity(
    session: AsyncSession, user: User, body: dict[str, Any]
) -> dict[str, Any]:
    """Mark Activity entries read or unread (UI only).

    Message entries move the conversation (or thread) read marker, like opening
    them or "Mark unread"; reaction entries keep a per-user override. With
    ``all: true`` every unread entry of ``filter`` is marked read.
    """
    read = body.get("read", True)
    if not isinstance(read, bool):
        raise ApiError("invalid_arguments")
    if body.get("all") is True:
        kind = body.get("filter", "all")
        if not isinstance(kind, str):
            raise ApiError("invalid_arguments")
        entries = [
            item
            for item in (await activity(session, user, kind, 1000))["items"]
            if item["unread"]
        ]
        read = True
    else:
        requested = body.get("items")
        if not isinstance(requested, list) or not requested:
            raise ApiError("invalid_arguments")
        entries = requested
    for entry in entries:
        if not isinstance(entry, dict):
            raise ApiError("invalid_arguments")
        if entry.get("kind") == "reaction":
            ident = entry.get("reaction_id")
            if not isinstance(ident, int) or isinstance(ident, bool):
                raise ApiError("invalid_arguments")
            statement = insert(ActivityMark).values(
                user_id=user.id, item=f"r:{ident}", value=1 if read else 0
            )
            await session.exec(  # pyright: ignore[reportCallIssue,reportArgumentType]
                statement.on_conflict_do_update(
                    index_elements=["user_id", "item"],
                    set_={"value": statement.excluded.value},
                )
            )
            continue
        channel = await member_channel(session, user, entry)
        ts = parse_ts(require(entry, "ts"))
        thread = entry.get("thread_ts")
        thread_ts = parse_ts(thread) if thread else 0
        if thread_ts == ts:
            thread_ts = 0
        await set_marker(
            session,
            user.id,
            channel.id,
            ts if read else ts - 1,
            thread_ts=thread_ts,
            forward_only=read,
        )
    await session.commit()
    return {"marked": len(entries)}


def register_unread_routes(app: FastAPI) -> None:
    @app.get("/ui/updates")
    @app.get("/ui/activity")
    @app.post("/ui/thread-mark")
    async def unread_views(request: Request) -> dict[str, object]:
        async with app.state.sessions() as session:
            user = await current_user(request, session)
            try:
                if request.url.path == "/ui/activity":
                    return {
                        "ok": True,
                        **await activity(
                            session,
                            user,
                            request.query_params.get("filter", "all"),
                            # Filters › "Cleared items".
                            include_cleared=request.query_params.get("cleared") == "1",
                        ),
                    }
                if request.url.path == "/ui/thread-mark":
                    body = await json_body(request)
                    return {
                        "ok": True,
                        **await mark_thread(session, user, body),
                    }
                # Polled by every open client: cheap per-conversation state.
                return {
                    "ok": True,
                    "channels": await read_states(session, user),
                    "activity_unread": (await activity(session, user))["unread_count"],
                }
            except ApiError as exc:
                await session.rollback()
                return {"ok": False, "error": exc.code, **exc.fields}


def register_ui_routes(app: FastAPI) -> None:
    @app.post("/ui/activity-mark")
    @app.post("/ui/activity-clear")
    async def activity_mark(request: Request) -> dict[str, object]:
        async with app.state.sessions() as session:
            user = await current_user(request, session)
            try:
                body = await json_body(request)
                if request.url.path == "/ui/activity-clear":
                    return {"ok": True, **await clear_activity(session, user, body)}
                return {"ok": True, **await mark_activity(session, user, body)}
            except ApiError as exc:
                await session.rollback()
                return {"ok": False, "error": exc.code, **exc.fields}
