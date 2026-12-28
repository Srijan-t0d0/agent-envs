"""Message rows as the JSON objects that the API returns."""

import copy
from typing import Any

from sqlalchemy import func
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from chatter.channel_events import MEMBERSHIP_EVENTS
from chatter.file_store import message_files
from chatter.forwarding import message_link_projection, snapshot_projection
from chatter.models import (
    Bot,
    Ephemeral,
    Message,
    Pin,
    Reaction,
    SavedItem,
    User,
    WorldMeta,
)
from chatter.thread_follows import subscribed_roots
from chatter.wire import make_ts


def bot_object(bot: Bot, team_id: str) -> dict[str, Any]:
    return {
        "id": bot.id,
        "deleted": bot.deleted,
        "name": bot.name,
        "updated": bot.updated,
        "app_id": bot.app_id,
        "user_id": bot.user_id,
        "icons": {
            size: f"https://chatter.test/bot-icons/{bot.id}_{size[6:]}.png"
            for size in ("image_36", "image_48", "image_72")
        },
        "team_id": team_id,
    }


async def bot_profiles(
    session: AsyncSession, user_ids: set[str]
) -> dict[str, dict[str, Any]]:
    """Message attribution fields for authors that are app bots."""
    rows = (await session.exec(select(Bot).where(col(Bot.user_id).in_(user_ids)))).all()
    if not rows:
        return {}
    team = await session.get(WorldMeta, "team_id")
    team_id = team.value if team else ""
    return {
        bot.user_id: {
            "bot_id": bot.id,
            "app_id": bot.app_id,
            "bot_profile": {
                key: value
                for key, value in bot_object(bot, team_id).items()
                if key != "user_id"
            },
        }
        for bot in rows
    }


async def ephemeral_objects(
    session: AsyncSession,
    viewer: User,
    channel_id: str,
    thread_ts: int | None,
    lower: int,
    upper: int | None,
) -> list[dict[str, Any]]:
    """UI-only projection of the viewer's ephemeral messages in a ts window."""
    query = select(Ephemeral).where(
        Ephemeral.channel_id == channel_id,
        Ephemeral.user_id == viewer.id,
        Ephemeral.ts >= lower,
        col(Ephemeral.thread_ts).is_(None)
        if thread_ts is None
        else Ephemeral.thread_ts == thread_ts,
    )
    if upper is not None:
        query = query.where(Ephemeral.ts <= upper)
    rows = (await session.exec(query)).all()
    bots = await bot_profiles(session, {row.author_id for row in rows})
    result = []
    for row in rows:
        item: dict[str, Any] = {
            "type": "message",
            "user": row.author_id,
            "text": row.text,
            "ts": make_ts(row.ts, None),
            "is_ephemeral": True,
        }
        item.update(bots.get(row.author_id, {}))
        if row.blocks is not None:
            item["blocks"] = row.blocks
        if row.thread_ts is not None:
            item["thread_ts"] = make_ts(row.thread_ts, None)
        result.append(item)
    return result


async def message_objects(
    session: AsyncSession,
    channel_id: str,
    rows: list[Message],
    *,
    display: bool = False,
    viewer: User | None = None,
) -> list[dict[str, Any]]:
    page_ts = [row.ts for row in rows]
    reply_stats = (
        await session.exec(
            select(Message.thread_ts, func.count(), func.max(Message.ts))
            .where(
                Message.channel_id == channel_id,
                col(Message.thread_ts).in_(page_ts),
                ~col(Message.deleted),
            )
            .group_by(col(Message.thread_ts))
        )
    ).all()
    reply_counts = {root: count for root, count, _ in reply_stats}
    # latest_reply on thread parents for the UI ("Last reply today at …").
    latest_replies = {root: latest for root, _, latest in reply_stats}
    reactions = (
        await session.exec(
            select(Reaction)
            .where(
                Reaction.channel_id == channel_id, col(Reaction.message_ts).in_(page_ts)
            )
            .order_by(col(Reaction.id))
        )
    ).all()
    grouped: dict[int, dict[str, list[str]]] = {}
    for reaction in reactions:
        grouped.setdefault(reaction.message_ts, {}).setdefault(
            reaction.name, []
        ).append(reaction.user_id)

    files = await message_files(session, channel_id, page_ts)
    pinned: dict[int, str] = {}
    starred: set[int] = set()
    if display and viewer is not None:
        pinned, starred = await display_marks(session, viewer, channel_id, page_ts)
    bots = await bot_profiles(session, {row.user_id for row in rows})
    subscribed: set[int] = set()
    if display and viewer is not None:
        subscribed = await subscribed_roots(
            session,
            viewer,
            channel_id,
            [
                row.ts
                for row in rows
                if row.thread_ts is None
                and (reply_counts.get(row.ts) or row.user_id == viewer.id)
            ],
        )
    messages = []
    for row in rows:
        if row.deleted:
            ts = make_ts(row.ts, None)
            messages.append(
                {
                    "ts": ts,
                    "thread_ts": ts,
                    "deleted": True,
                    "reply_count": reply_counts.get(row.ts, 0),
                }
            )
            continue
        message: dict[str, Any] = {
            "type": "message",
            "user": row.user_id,
            "text": row.text,
            "ts": make_ts(row.ts, None),
        }
        if row.user_id in bots:
            message.update(bots[row.user_id])
        if row.blocks is not None:
            message["blocks"] = row.blocks
        if row.ts in files:
            message.update(files=files[row.ts], upload=True, display_as_bot=False)
        if row.forward_snapshot is not None:
            snapshot = copy.deepcopy(row.forward_snapshot)
            attachment: dict[str, Any] = {
                "author_name": snapshot["author_name"],
                "text": snapshot["text"],
                "fallback": snapshot["text"],
                "title": "Private channel"
                if snapshot["is_private"] and snapshot["kind"] == "channel"
                else snapshot["label"],
                "title_link": snapshot["permalink"],
                "ts": snapshot["ts"],
            }
            if snapshot["blocks"] is not None:
                attachment["blocks"] = snapshot["blocks"]
            message["attachments"] = [attachment]
            if display:
                assert viewer is not None
                message["forward_snapshot"] = await snapshot_projection(
                    session, viewer, snapshot
                )
        if display:
            assert viewer is not None
            message["message_link"] = (
                await message_link_projection(session, viewer, row.message_link)
                if row.message_link is not None
                else None
            )
        if row.ts in pinned:
            message.update(pinned_to=[channel_id], pinned_by=pinned[row.ts])
        if row.ts in starred:
            message["is_starred"] = True
        if row.subtype in ("group_name", "channel_name"):
            message.update(
                subtype=row.subtype, old_name=row.old_value, name=row.new_value
            )
        elif row.subtype in ("group_topic", "channel_topic"):
            message.update(subtype=row.subtype, topic=row.new_value)
        elif row.subtype == "channel_purpose":
            message.update(subtype=row.subtype, purpose=row.new_value)
        elif row.subtype in MEMBERSHIP_EVENTS:
            message["subtype"] = row.subtype
            if row.old_value:
                message["inviter"] = row.old_value
        if row.edited_ts is not None:
            message["edited"] = {
                "user": row.user_id,
                "ts": make_ts(row.edited_ts, None),
            }
        replies = reply_counts.get(row.ts, 0)
        if row.thread_ts is not None:
            message["thread_ts"] = make_ts(row.thread_ts, None)
            if row.broadcast:
                message["subtype"] = "thread_broadcast"
        elif replies:
            message.update(thread_ts=message["ts"], reply_count=replies)
            if display:
                message["latest_reply"] = make_ts(latest_replies[row.ts], None)
            if display and viewer is not None:
                message["subscribed"] = row.ts in subscribed
        elif display and viewer is not None and row.user_id == viewer.id:
            # Own messages offer "Turn off notifications for replies" too.
            message["subscribed"] = row.ts in subscribed
        if row.ts in grouped:
            message["reactions"] = [
                {"name": name, "users": users, "count": len(users)}
                for name, users in grouped[row.ts].items()
            ]
        messages.append(message)
    return messages


async def display_marks(
    session: AsyncSession, viewer: User, channel_id: str, page_ts: list[int]
) -> tuple[dict[int, str], set[int]]:
    """Pinner per pinned message ts and the viewer's saved ts on a page."""
    pins = (
        await session.exec(
            select(Pin).where(Pin.channel_id == channel_id, col(Pin.ts).in_(page_ts))
        )
    ).all()
    saved = (
        await session.exec(
            select(SavedItem.ts).where(
                SavedItem.user_id == viewer.id,
                SavedItem.channel_id == channel_id,
                col(SavedItem.ts).in_(page_ts),
            )
        )
    ).all()
    return {pin.ts: pin.user_id for pin in pins}, set(saved)
