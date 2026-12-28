"""Per-user conversation preferences: starred conversations and per-channel
notification settings (Slack's "Star channel" and "Edit notifications").

Stars are exposed publicly through ``stars.add``/``stars.remove``/``stars.list``
with only ``channel`` (see saved.py). Notification levels are internal, like
Slack's ``users.prefs``, and served by the private ``/ui/channel-prefs`` route.
The bootstrap and ``/ui/sidebar`` payloads carry ``starred_channels``,
``muted_channels`` and ``channel_notifications`` for the sidebar.
"""

from typing import Any

from fastapi import FastAPI, HTTPException, Request
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from chatter.conversations import visible_channel
from chatter.models import ChannelPref, Token, User, WorldMeta
from chatter.wire import ApiError

LEVELS = ("default", "all", "mentions", "nothing")


async def _now_us(session: AsyncSession) -> int:
    clock = await session.get(WorldMeta, "clock_us")
    assert clock is not None
    return int(clock.value)


async def _pref(session: AsyncSession, user: User, channel_id: str) -> ChannelPref:
    row = await session.get(ChannelPref, (user.id, channel_id))
    return row or ChannelPref(user_id=user.id, channel_id=channel_id)


FLAGS = ("desktop", "mobile", "badge_all", "follow_threads")
FLAG_DEFAULTS = {
    "desktop": True,
    "mobile": True,
    "badge_all": False,
    "follow_threads": False,
}


def _is_default(row: ChannelPref) -> bool:
    return (
        row.starred_us is None
        and row.notifications == "default"
        and not row.muted
        and row.muted_until_us is None
        and all(getattr(row, key) == value for key, value in FLAG_DEFAULTS.items())
    )


def _muted(row: ChannelPref, now_us: int) -> bool:
    return row.muted or (row.muted_until_us is not None and row.muted_until_us > now_us)


async def _store(session: AsyncSession, row: ChannelPref) -> None:
    existing = await session.get(ChannelPref, (row.user_id, row.channel_id))
    if _is_default(row):
        if existing is not None:
            await session.delete(existing)
    else:
        session.add(row)
    await session.commit()


def pref_object(row: ChannelPref, now_us: int = 0) -> dict[str, Any]:
    until = (
        row.muted_until_us
        if row.muted_until_us and row.muted_until_us > now_us
        else None
    )
    return {
        "channel": row.channel_id,
        "starred": row.starred_us is not None,
        "notifications": row.notifications,
        "muted": row.muted,
        # B1 (CH4): temporary mute end (seconds) and Advanced settings flags.
        "muted_until": until // 1_000_000 if until else None,
        **{key: getattr(row, key) for key in FLAGS},
    }


async def star_channel(session: AsyncSession, user: User, channel_id: str) -> None:
    channel = await visible_channel(session, user, {"channel": channel_id})
    row = await _pref(session, user, channel.id)
    if row.starred_us is not None:
        raise ApiError("already_starred")
    latest = (
        await session.exec(
            select(ChannelPref.starred_us)
            .where(
                ChannelPref.user_id == user.id, col(ChannelPref.starred_us).is_not(None)
            )
            .order_by(col(ChannelPref.starred_us).desc())
            .limit(1)
        )
    ).first()
    row.starred_us = max(await _now_us(session), (latest or 0) + 1)
    await _store(session, row)


async def unstar_channel(session: AsyncSession, user: User, channel_id: str) -> None:
    row = await session.get(ChannelPref, (user.id, channel_id))
    if row is None or row.starred_us is None:
        raise ApiError("not_starred")
    row.starred_us = None
    await _store(session, row)


async def starred_rows(session: AsyncSession, user: User) -> list[ChannelPref]:
    return list(
        (
            await session.exec(
                select(ChannelPref)
                .where(
                    ChannelPref.user_id == user.id,
                    col(ChannelPref.starred_us).is_not(None),
                )
                .order_by(col(ChannelPref.starred_us).desc())
            )
        ).all()
    )


async def sidebar_prefs(session: AsyncSession, user: User) -> dict[str, Any]:
    """Field names consumed by the sidebar (bootstrap and /ui/sidebar)."""
    rows = (
        await session.exec(select(ChannelPref).where(ChannelPref.user_id == user.id))
    ).all()
    now_us = await _now_us(session)
    starred = sorted(
        (row for row in rows if row.starred_us is not None),
        key=lambda row: row.starred_us or 0,
    )
    return {
        "starred_channels": [row.channel_id for row in starred],
        "muted_channels": sorted(row.channel_id for row in rows if _muted(row, now_us)),
        "channel_notifications": {
            row.channel_id: row.notifications
            for row in rows
            if row.notifications != "default"
        },
    }


async def get_prefs(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    channel = await visible_channel(session, user, args)
    return pref_object(await _pref(session, user, channel.id), await _now_us(session))


async def set_prefs(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    channel = await visible_channel(session, user, args)
    row = await _pref(session, user, channel.id)
    if "notifications" in args:
        if args["notifications"] not in LEVELS:
            raise ApiError("invalid_arguments")
        row.notifications = args["notifications"]
    if "muted" in args:
        if not isinstance(args["muted"], bool):
            raise ApiError("invalid_arguments")
        row.muted = args["muted"]
        row.muted_until_us = None
    if "mute_for" in args:
        # B1 (CH4): Slack's "Temporarily mute…" (1 hour / Until tomorrow).
        now_us = await _now_us(session)
        if args["mute_for"] == "1h":
            row.muted_until_us = now_us + 3600 * 1_000_000
        elif args["mute_for"] == "tomorrow":
            offset = user.tz_offset * 1_000_000
            day = 86400 * 1_000_000
            local_midnight = (now_us + offset) // day * day + day
            row.muted_until_us = local_midnight + 9 * 3600 * 1_000_000 - offset
        else:
            raise ApiError("invalid_arguments")
    for key in FLAGS:
        if key in args:
            if not isinstance(args[key], bool):
                raise ApiError("invalid_arguments")
            setattr(row, key, args[key])
    if "starred" in args:
        if not isinstance(args["starred"], bool):
            raise ApiError("invalid_arguments")
        if args["starred"] and row.starred_us is None:
            row.starred_us = await _now_us(session)
        elif not args["starred"]:
            row.starred_us = None
    result = pref_object(row, await _now_us(session))
    await _store(session, row)
    return result


def register_ui_routes(app: FastAPI) -> None:
    @app.get("/ui/channel-prefs")
    @app.post("/ui/channel-prefs")
    async def channel_prefs(request: Request) -> dict[str, object]:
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
                    args: dict[str, Any] = dict(request.query_params)
                    if "channel" not in args:
                        return {"ok": True, **await sidebar_prefs(session, user)}
                    return {"ok": True, "prefs": await get_prefs(session, user, args)}
                try:
                    body = await request.json()
                except ValueError:
                    raise ApiError("invalid_arguments") from None
                if not isinstance(body, dict):
                    raise ApiError("invalid_arguments")
                return {"ok": True, "prefs": await set_prefs(session, user, body)}
            except ApiError as exc:
                await session.rollback()
                return {"ok": False, "error": exc.code, **exc.fields}
