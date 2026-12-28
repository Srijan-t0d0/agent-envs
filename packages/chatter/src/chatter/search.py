"""Slack-shaped search over conversations the caller belongs to.

Case-insensitive substring terms (AND), quoted phrases and the common
modifiers in:, from:, before:/after:/on:/during:, has:link, has:file,
is:thread, is:dm (DMs and group DMs only) and to:me (mentions the caller or
is a DM to them). Also is:saved, is:todo, is:pinned, with:@user (DMs with them
or threads they replied in), is:member (only conversations the caller joined)
and -is:bot (exclude bot messages). sort=score ranks whole-query matches first.
Results are newest first unless sort_dir=asc. Messages come from conversations
the caller is a member of plus public channels they have not joined (as in
Slack); private channels, DMs and other worlds never appear.
Files are searched only in joined conversations.
"""

import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any
from urllib.parse import urlencode

from sqlalchemy import exists, func, or_
from sqlalchemy.orm import aliased
from sqlalchemy.sql import ColumnElement
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from chatter.arguments import validate_text
from chatter.files import file_object, positive
from chatter.models import (
    Channel,
    File,
    Member,
    Message,
    Pin,
    SavedItem,
    User,
    WorldMeta,
)
from chatter.wire import ApiError, make_ts

TOKEN = re.compile(r'"[^"]*"|\S+')
LINK = ("%http://%", "%https://%")


@dataclass
class Query:
    terms: list[str] = field(default_factory=list)
    channels: list[str] = field(default_factory=list)  # in: targets (raw)
    users: list[str] = field(default_factory=list)  # from: targets (raw)
    before: date | None = None
    after: date | None = None
    on: list[tuple[date, date]] = field(default_factory=list)
    has_link: bool = False
    has_file: bool = False
    is_thread: bool = False
    is_dm: bool = False
    to_me: bool = False
    # The results view's More ▾ filters.
    is_saved: bool = False
    is_todo: bool = False
    is_pinned: bool = False
    only_member: bool = False
    exclude_bots: bool = False
    with_users: list[str] = field(default_factory=list)


def parse_date(value: str, *, span: bool = False) -> tuple[date, date] | None:
    """YYYY-MM-DD, YYYY-MM (month) or YYYY (year); returns [start, end)."""
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            day = date.fromisoformat(value)
            return day, day + timedelta(days=1)
        if span and re.fullmatch(r"\d{4}-\d{2}", value):
            start = date.fromisoformat(value + "-01")
            end = date(start.year + start.month // 12, start.month % 12 + 1, 1)
            return start, end
        if span and re.fullmatch(r"\d{4}", value):
            return date(int(value), 1, 1), date(int(value) + 1, 1, 1)
    except ValueError:
        return None
    return None


def parse_query(raw: str) -> Query:
    query = Query()
    for token in TOKEN.findall(raw):
        if token.startswith('"'):
            phrase = token.strip('"').strip()
            if phrase:
                query.terms.append(phrase)
            continue
        if token.lower() in ("-is:bot", "-is:bots"):
            query.exclude_bots = True
            continue
        key, sep, value = token.partition(":")
        key = key.lower()
        if sep and value:
            flag = {
                "saved": "is_saved",
                "todo": "is_todo",
                "pinned": "is_pinned",
                "member": "only_member",
            }
            if key == "is" and value.lower() in flag:
                setattr(query, flag[value.lower()], True)
                continue
            if key == "with":
                query.with_users.append(value)
                continue
            if key == "in":
                query.channels.append(value)
                continue
            if key == "from":
                query.users.append(value)
                continue
            if key in ("before", "after", "on", "during"):
                parsed = parse_date(value, span=key in ("on", "during"))
                if parsed is not None:
                    if key == "before":
                        query.before = parsed[0]
                    elif key == "after":
                        query.after = parsed[1]
                    else:
                        query.on.append(parsed)
                    continue
            if key == "has" and value.lower() in ("link", "file", "files"):
                if value.lower() == "link":
                    query.has_link = True
                else:
                    query.has_file = True
                continue
            if key == "is" and value.lower() == "thread":
                query.is_thread = True
                continue
            if key == "is" and value.lower() in ("dm", "dms"):
                query.is_dm = True
                continue
            if key == "to" and value.lower() in ("me", "@me"):
                query.to_me = True
                continue
        query.terms.append(token)
    return query


def query_arg(args: dict[str, Any]) -> str:
    raw = args.get("query")
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        raise ApiError("no_query")
    if not isinstance(raw, str):
        raise ApiError("invalid_arguments")
    validate_text(raw, "invalid_arguments")
    return raw.strip()


def like(term: str) -> str:
    escaped = term.lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


async def resolve_user(session: AsyncSession, me: User, raw: str) -> str | None:
    value = raw.strip()
    mention = re.fullmatch(r"<@([A-Z0-9]+)(?:\|[^>]*)?>", value)
    if mention:
        value = mention.group(1)
    value = value.removeprefix("@")
    if value.lower() == "me":
        return me.id
    for user in (await session.exec(select(User))).all():
        if value in (user.id,) or value.lower() in (
            user.name.lower(),
            user.display_name.lower(),
            user.real_name.lower(),
        ):
            return user.id
    return None


async def resolve_channels(
    session: AsyncSession, me: User, raw: str, joined: list[Channel]
) -> set[str]:
    """Return matching joined conversation ids (empty when nothing matches)."""
    value = raw.strip()
    mention = re.fullmatch(r"<#([A-Z0-9]+)(?:\|[^>]*)?>", value)
    if mention:
        return {c.id for c in joined if c.id == mention.group(1)}
    if value.startswith("@") or re.fullmatch(r"<@[A-Z0-9]+(?:\|[^>]*)?>", value):
        other = await resolve_user(session, me, value)
        if other is None:
            return set()
        result = set()
        for channel in joined:
            if channel.kind != "im":
                continue
            members = {
                m.user_id
                for m in (
                    await session.exec(
                        select(Member).where(Member.channel_id == channel.id)
                    )
                ).all()
            }
            if members == {me.id, other} or (other == me.id and members == {me.id}):
                result.add(channel.id)
        return result
    name = value.removeprefix("#").lower()
    return {
        c.id
        for c in joined
        if c.id == value or (c.kind != "im" and c.name.lower() == name)
    }


async def joined_channels(session: AsyncSession, user: User) -> list[Channel]:
    return list(
        (
            await session.exec(
                select(Channel)
                .join(Member, col(Member.channel_id) == col(Channel.id))
                .where(Member.user_id == user.id)
            )
        ).all()
    )


def day_us(user: User, day: date) -> int:
    # Interpret dates in the caller's timezone.
    epoch = (day - date(1970, 1, 1)).days * 86_400 - user.tz_offset
    return epoch * 1_000_000


async def scope(
    session: AsyncSession, user: User, query: Query, *, public: bool = False
) -> tuple[list[Channel], set[str] | None, list[str] | None]:
    """Searchable conversations, allowed channel ids and allowed author ids.

    With public=True, unjoined public channels are searchable too.
    """
    joined = await joined_channels(session, user)
    if public:
        known = {c.id for c in joined}
        joined += [
            c
            for c in (
                await session.exec(
                    select(Channel).where(
                        Channel.kind == "channel", ~col(Channel.is_private)
                    )
                )
            ).all()
            if c.id not in known
        ]
    allowed: set[str] | None = None
    for raw in query.channels:
        found = await resolve_channels(session, user, raw, joined)
        allowed = found if allowed is None else allowed & found
    authors: list[str] | None = None
    for raw in query.users:
        found = await resolve_user(session, user, raw)
        authors = [found] if found else []
        if not found:
            break
    return joined, allowed, authors


async def date_filters(
    session: AsyncSession, user: User, query: Query, column: Any
) -> list[ColumnElement[bool]]:
    filters: list[ColumnElement[bool]] = []
    if query.before is not None:
        filters.append(column < day_us(user, query.before))
    if query.after is not None:
        filters.append(column >= day_us(user, query.after))
    for start, end in query.on:
        filters.append(column >= day_us(user, start))
        filters.append(column < day_us(user, end))
    return filters


async def view_filters(
    session: AsyncSession, user: User, query: Query, joined: list[Channel]
) -> list[Any]:
    """The results view's filters: is:saved/todo/pinned, -is:bot and with:@user."""
    filters: list[Any] = []
    for flag, todo in ((query.is_saved, False), (query.is_todo, True)):
        if flag:
            filters.append(
                exists().where(
                    SavedItem.user_id == user.id,
                    SavedItem.channel_id == Message.channel_id,
                    SavedItem.ts == Message.ts,
                    SavedItem.todo == todo,
                )
            )
    if query.is_pinned:
        filters.append(
            exists().where(Pin.channel_id == Message.channel_id, Pin.ts == Message.ts)
        )
    if query.exclude_bots:
        bots = select(User.id).where(col(User.is_bot))
        filters.append(~col(Message.user_id).in_(bots))
    for raw in query.with_users:
        other = await resolve_user(session, user, raw)
        if other is None:
            filters.append(col(Message.channel_id).in_([""]))
            continue
        direct = [c.id for c in joined if c.kind in ("im", "mpim")]
        shared = select(Member.channel_id).where(
            Member.user_id == other, col(Member.channel_id).in_(direct or [""])
        )
        # Threads they took part in: they replied, or wrote the root of a reply.
        reply = aliased(Message)
        root = func.coalesce(Message.thread_ts, Message.ts)
        filters.append(
            or_(
                col(Message.channel_id).in_(shared),
                exists().where(
                    reply.channel_id == Message.channel_id,
                    reply.user_id == other,
                    or_(
                        reply.thread_ts == root,
                        (reply.ts == root) & col(Message.thread_ts).is_not(None),
                    ),
                ),
            )
        )
    return filters


def paging(total: int, count: int, page: int) -> dict[str, Any]:
    pages = max(1, -(-total // count))
    first = min(total, (page - 1) * count + 1) if total else 0
    last = min(total, page * count)
    return {
        "paging": {"count": count, "total": total, "page": page, "pages": pages},
        "pagination": {
            "total_count": total,
            "page": page,
            "per_page": count,
            "page_count": pages,
            "first": first,
            "last": last,
        },
    }


def channel_summary(channel: Channel, user: User, other: str | None) -> dict[str, Any]:
    return {
        "id": channel.id,
        "is_channel": channel.kind == "channel" and not channel.is_private,
        "is_group": channel.kind == "channel" and channel.is_private,
        "is_im": channel.kind == "im",
        "is_mpim": channel.kind == "mpim",
        "is_private": channel.is_private or channel.kind != "channel",
        "is_archived": channel.is_archived,
        "is_shared": False,
        "is_ext_shared": False,
        "is_org_shared": False,
        "name": other if channel.kind == "im" and other else channel.name,
    }


async def permalink(session: AsyncSession, row: Message) -> str:
    url = await session.get(WorldMeta, "url")
    base = (url.value if url else "https://chatter.test/").rstrip("/")
    ts = make_ts(row.ts, None)
    link = f"{base}/archives/{row.channel_id}/p{ts.replace('.', '')}"
    if row.thread_ts is not None:
        link += "?" + urlencode(
            {"thread_ts": make_ts(row.thread_ts, None), "cid": row.channel_id}
        )
    return link


async def find_messages(
    session: AsyncSession, user: User, query: Query, args: dict[str, Any]
) -> dict[str, Any]:
    count = positive(args, "count", 20, 100)
    page = positive(args, "page", 1, 100)
    joined, allowed, authors = await scope(
        session, user, query, public=not query.only_member
    )
    ids = {c.id for c in joined}
    if allowed is not None:
        ids &= allowed
    filters: list[Any] = [
        col(Message.channel_id).in_(ids or [""]),
        ~col(Message.deleted),
        col(Message.subtype).is_(None),
    ]
    filters += await view_filters(session, user, query, joined)
    if authors is not None:
        filters.append(col(Message.user_id).in_(authors or [""]))
    for term in query.terms:
        filters.append(func.lower(Message.text).like(like(term), escape="\\"))
    if query.has_link:
        filters.append(or_(*(col(Message.text).ilike(p) for p in LINK)))
    if query.has_file:
        filters.append(
            exists().where(
                File.channel_id == Message.channel_id,
                File.message_ts == Message.ts,
                ~col(File.deleted),
            )
        )
    if query.is_thread:
        reply = aliased(Message)
        filters.append(
            or_(
                col(Message.thread_ts).is_not(None),
                exists().where(
                    reply.channel_id == Message.channel_id,
                    reply.thread_ts == Message.ts,
                    ~col(reply.deleted),
                ),
            )
        )
    direct = [c.id for c in joined if c.kind in ("im", "mpim")]
    if query.is_dm:
        filters.append(col(Message.channel_id).in_(direct or [""]))
    if query.to_me:
        filters.append(
            or_(
                col(Message.text).contains(f"<@{user.id}>", autoescape=True),
                (col(Message.channel_id).in_(direct or [""]))
                & (Message.user_id != user.id),
            )
        )
    filters += await date_filters(session, user, query, col(Message.ts))
    total = (
        await session.exec(select(func.count()).select_from(Message).where(*filters))
    ).one()
    descending = str(args.get("sort_dir", "desc")).lower() != "asc"
    order = col(Message.ts).desc() if descending else col(Message.ts).asc()
    ranking: list[Any] = []
    if str(args.get("sort", "timestamp")).lower() == "score" and query.terms:
        # Most relevant: messages containing the whole query text first.
        phrase = like(" ".join(query.terms))
        ranking.append(func.lower(Message.text).like(phrase, escape="\\").desc())
    rows = (
        await session.exec(
            select(Message)
            .where(*filters)
            .order_by(*ranking, order, col(Message.channel_id))
            .offset((page - 1) * count)
            .limit(count)
        )
    ).all()
    by_id = {c.id: c for c in joined}
    team = await session.get(WorldMeta, "team_id")
    names = {u.id: u.name for u in (await session.exec(select(User))).all()}
    matches = []
    for row in rows:
        channel = by_id[row.channel_id]
        other = None
        if channel.kind == "im":
            members = (
                await session.exec(
                    select(Member.user_id).where(Member.channel_id == channel.id)
                )
            ).all()
            other = next((m for m in members if m != user.id), user.id)
        ts = make_ts(row.ts, None)
        match: dict[str, Any] = {
            "type": "message",
            "iid": f"{row.channel_id}-{ts}",
            "channel": channel_summary(channel, user, other),
            "user": row.user_id,
            "username": names.get(row.user_id, ""),
            "ts": ts,
            "text": row.text,
            "permalink": await permalink(session, row),
            "team": team.value if team else "",
        }
        if row.blocks is not None:
            match["blocks"] = row.blocks
        if row.thread_ts is not None:
            match["thread_ts"] = make_ts(row.thread_ts, None)
        files = (
            await session.exec(
                select(File).where(
                    File.channel_id == row.channel_id,
                    File.message_ts == row.ts,
                    ~col(File.deleted),
                )
            )
        ).all()
        if files:
            match["files"] = [await file_object(session, f) for f in files]
        matches.append(match)
    return {"total": total, **paging(total, count, page), "matches": matches}


async def find_files(
    session: AsyncSession, user: User, query: Query, args: dict[str, Any]
) -> dict[str, Any]:
    count = positive(args, "count", 20, 100)
    page = positive(args, "page", 1, 100)
    joined, allowed, authors = await scope(session, user, query)
    ids = {c.id for c in joined}
    if allowed is not None:
        ids &= allowed
    filters: list[Any] = [
        ~col(File.deleted),
        col(File.channel_id).in_(ids or [""]),
    ]
    if authors is not None:
        filters.append(col(File.user_id).in_(authors or [""]))
    for term in query.terms:
        pattern = like(term)
        filters.append(
            or_(
                func.lower(File.name).like(pattern, escape="\\"),
                func.lower(File.title).like(pattern, escape="\\"),
            )
        )
    filters += await date_filters(session, user, query, col(File.created_us))
    total = (
        await session.exec(select(func.count()).select_from(File).where(*filters))
    ).one()
    descending = str(args.get("sort_dir", "desc")).lower() != "asc"
    order = col(File.created_us).desc() if descending else col(File.created_us).asc()
    rows = (
        await session.exec(
            select(File)
            .where(*filters)
            .order_by(order)
            .offset((page - 1) * count)
            .limit(count)
        )
    ).all()
    return {
        "total": total,
        **paging(total, count, page),
        "matches": [await file_object(session, row) for row in rows],
    }


async def search_messages(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    raw = query_arg(args)
    return {
        "query": raw,
        "messages": await find_messages(session, user, parse_query(raw), args),
    }


async def search_files(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    raw = query_arg(args)
    return {
        "query": raw,
        "files": await find_files(session, user, parse_query(raw), args),
    }


async def search_all(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    raw = query_arg(args)
    query = parse_query(raw)
    return {
        "query": raw,
        "messages": await find_messages(session, user, query, args),
        "files": await find_files(session, user, query, args),
    }


METHODS = {
    "search.all": search_all,
    "search.files": search_files,
    "search.messages": search_messages,
}
