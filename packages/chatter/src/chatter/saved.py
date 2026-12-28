"""V6 lean: saved items (legacy stars), pins and reminders.

Saved items are personal; pins are shared by conversation members; reminders
are personal and delivered once as a Slackbot DM when the world clock reaches
their time (see deliver_reminders, called from scheduling.advance_clock).
"""

import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from chatter import channel_prefs
from chatter.arguments import validate_text
from chatter.conversations import (
    chat_post_message,
    conversations_open,
    message_objects,
    require_channel,
    timestamp_value,
    visible_channel,
)
from chatter.models import (
    Channel,
    ChannelPref,
    Member,
    Message,
    Pin,
    Reminder,
    SavedItem,
    TodoNote,
    Token,
    User,
    WorldMeta,
)
from chatter.wire import ApiError, make_ts

SLACKBOT = "USLACKBOT"


async def now_us(session: AsyncSession) -> int:
    clock = await session.get(WorldMeta, "clock_us")
    assert clock is not None
    return int(clock.value)


async def permalink(session: AsyncSession, channel_id: str, ts: int) -> str:
    url = await session.get(WorldMeta, "url")
    base = (url.value if url else "https://chatter.test/").rstrip("/")
    link = f"{base}/archives/{channel_id}/p{make_ts(ts, None).replace('.', '')}"
    row = await session.get(Message, (channel_id, ts))
    if row is not None and row.thread_ts is not None:
        parent = make_ts(row.thread_ts, None)
        link += f"?thread_ts={parent}&cid={channel_id}"
    return link


def item_args(args: dict[str, Any]) -> tuple[str, int]:
    channel, ts = args.get("channel"), args.get("timestamp")
    if not channel or not ts:
        raise ApiError("no_item_specified")
    if not isinstance(channel, str):
        raise ApiError("invalid_arguments")
    validate_text(channel, "invalid_arguments")
    return channel, timestamp_value(ts, "message_not_found")


async def live_message(session: AsyncSession, channel_id: str, ts: int) -> Message:
    row = await session.get(Message, (channel_id, ts))
    if row is None or row.deleted or row.subtype is not None:
        raise ApiError("message_not_found")
    return row


async def accessible(session: AsyncSession, user: User, channel_id: str) -> bool:
    channel = await session.get(Channel, channel_id)
    if channel is None:
        return False
    if channel.kind == "channel" and not channel.is_private:
        return True
    return await session.get(Member, (channel_id, user.id)) is not None


async def message_item(
    session: AsyncSession, user: User, channel_id: str, ts: int
) -> dict[str, Any]:
    """Full message for accessible live targets, else a content-free placeholder."""
    row = await session.get(Message, (channel_id, ts))
    if row is None or row.deleted or not await accessible(session, user, channel_id):
        return {
            "type": "message",
            "channel": channel_id,
            "message": {"ts": make_ts(ts, None), "unavailable": True},
        }
    message = (await message_objects(session, channel_id, [row]))[0]
    message["permalink"] = await permalink(session, channel_id, ts)
    return {"type": "message", "channel": channel_id, "message": message}


def paging_args(args: dict[str, Any]) -> tuple[int, int]:
    try:
        count = max(1, min(int(args.get("count", 100)), 1000))
        page = max(1, int(args.get("page", 1)))
    except (TypeError, ValueError) as exc:
        raise ApiError("invalid_arguments") from exc
    return count, page


# Saved items (stars) -------------------------------------------------------


def channel_only(args: dict[str, Any]) -> bool:
    """Slack stars a whole conversation when only ``channel`` is given."""
    return (
        bool(args.get("channel")) and not args.get("timestamp") and not args.get("file")
    )


async def stars_add(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    if channel_only(args):
        channel_id, _ = conversation_arg(args)
        await channel_prefs.star_channel(session, user, channel_id)
        return {}
    channel_id, ts = item_args(args)
    channel = await visible_channel(session, user, {"channel": channel_id})
    await live_message(session, channel.id, ts)
    if await session.get(SavedItem, (user.id, channel.id, ts)) is not None:
        raise ApiError("already_starred")
    created = max(await now_us(session), await latest_saved_us(session, user) + 1)
    session.add(
        SavedItem(user_id=user.id, channel_id=channel.id, ts=ts, created_us=created)
    )
    await session.commit()
    return {}


async def latest_saved_us(session: AsyncSession, user: User) -> int:
    rows = await session.exec(
        select(SavedItem.created_us)
        .where(SavedItem.user_id == user.id)
        .order_by(col(SavedItem.created_us).desc())
        .limit(1)
    )
    return rows.first() or 0


def conversation_arg(args: dict[str, Any]) -> tuple[str, None]:
    channel = args.get("channel")
    if not isinstance(channel, str):
        raise ApiError("invalid_arguments")
    validate_text(channel, "invalid_arguments")
    return channel, None


async def stars_remove(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    if channel_only(args):
        channel_id, _ = conversation_arg(args)
        await channel_prefs.unstar_channel(session, user, channel_id)
        return {}
    channel_id, ts = item_args(args)
    row = await session.get(SavedItem, (user.id, channel_id, ts))
    if row is None:
        raise ApiError("not_starred")
    await session.delete(row)
    await session.commit()
    return {}


async def saved_rows(
    session: AsyncSession, user: User, state: str | None, kind: str = "all"
) -> list[SavedItem]:
    query = select(SavedItem).where(SavedItem.user_id == user.id)
    if kind in ("todo", "saved"):
        query = query.where(SavedItem.todo == (kind == "todo"))
    if state == "in_progress":
        query = query.where(col(SavedItem.completed_us).is_(None))
    elif state == "completed":
        query = query.where(col(SavedItem.completed_us).is_not(None))
    return list(
        (await session.exec(query.order_by(col(SavedItem.created_us).desc()))).all()
    )


async def stars_list(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    from chatter.apps import cursor_page

    count, page = paging_args(args)
    # Messages and starred conversations, newest star first.
    rows: list[SavedItem | ChannelPref] = [
        *await saved_rows(session, user, None),
        *[
            row
            for row in await channel_prefs.starred_rows(session, user)
            if await accessible(session, user, row.channel_id)
        ],
    ]
    rows.sort(
        key=lambda row: (
            -(row.created_us if isinstance(row, SavedItem) else row.starred_us or 0)
        )
    )
    next_cursor = ""
    if "cursor" in args or "limit" in args:
        selected, next_cursor = cursor_page(rows, args)
    else:
        selected = rows[(page - 1) * count : page * count]
    items = []
    for row in selected:
        if isinstance(row, ChannelPref):
            channel = await session.get(Channel, row.channel_id)
            assert channel is not None
            kind = {"im": "im", "mpim": "group"}.get(channel.kind, "channel")
            items.append(
                {
                    "type": kind,
                    "channel": row.channel_id,
                    "date_create": (row.starred_us or 0) // 1_000_000,
                }
            )
            continue
        item = await message_item(session, user, row.channel_id, row.ts)
        item["date_create"] = row.created_us // 1_000_000
        items.append(item)
    total = len(rows)
    return {
        "items": items,
        "paging": {
            "count": count,
            "total": total,
            "page": page,
            "pages": max(1, -(-total // count)),
        },
        "response_metadata": {"next_cursor": next_cursor},
    }


async def reminder_due(
    session: AsyncSession, user: User
) -> tuple[dict[Any, int], dict[str, int]]:
    """Earliest open reminder time per (channel, ts) and per reminder id."""
    rows = (
        await session.exec(
            select(Reminder).where(
                Reminder.user_id == user.id,
                ~col(Reminder.deleted),
                Reminder.complete_ts == 0,
            )
        )
    ).all()
    by_message: dict[Any, int] = {}
    for row in rows:
        if row.channel_id is not None and row.message_ts is not None:
            key = (row.channel_id, row.message_ts)
            by_message[key] = min(by_message.get(key, row.time), row.time)
    return by_message, {row.id: row.time for row in rows}


async def note_rows(
    session: AsyncSession, user: User, state: str | None
) -> list[TodoNote]:
    query = select(TodoNote).where(TodoNote.user_id == user.id)
    if state == "in_progress":
        query = query.where(col(TodoNote.completed_us).is_(None))
    elif state == "completed":
        query = query.where(col(TodoNote.completed_us).is_not(None))
    return list((await session.exec(query)).all())


async def ui_saved(
    session: AsyncSession, user: User, state: str, kind: str = "all"
) -> dict[str, Any]:
    if state not in ("in_progress", "completed", "all") or kind not in (
        "all",
        "todo",
        "saved",
    ):
        raise ApiError("invalid_arguments")
    now_s = await now_us(session) // 1_000_000
    by_message, by_id = await reminder_due(session, user)
    wanted = None if state == "all" else state
    items: list[tuple[int, dict[str, Any]]] = []
    for row in await saved_rows(session, user, wanted, kind):
        item = await message_item(session, user, row.channel_id, row.ts)
        due = by_message.get((row.channel_id, row.ts), 0)
        item.update(
            state="completed" if row.completed_us is not None else "in_progress",
            todo=row.todo,
            date_saved=row.created_us // 1_000_000,
            date_completed=(row.completed_us or 0) // 1_000_000,
            due=due,
            overdue=bool(due) and due <= now_s and row.completed_us is None,
        )
        items.append((row.created_us, item))
    notes = await note_rows(session, user, wanted) if kind != "saved" else []
    for note in notes:
        # B4 (AT1): free-text to-dos ride along in the To-dos list.
        due = by_id.get(note.reminder_id or "", 0)
        items.append(
            (
                note.created_us,
                {
                    "type": "todo",
                    "id": note.id,
                    "text": note.text,
                    "state": "completed"
                    if note.completed_us is not None
                    else "in_progress",
                    "todo": True,
                    "date_saved": note.created_us // 1_000_000,
                    "date_completed": (note.completed_us or 0) // 1_000_000,
                    "due": due,
                    "overdue": bool(due) and due <= now_s and note.completed_us is None,
                },
            )
        )
    items.sort(key=lambda pair: -pair[0])
    counts = {
        name: len(await saved_rows(session, user, name, kind))
        + (len(await note_rows(session, user, name)) if kind != "saved" else 0)
        for name in ("in_progress", "completed")
    }
    return {"items": [item for _, item in items], "counts": counts}


async def ui_todo_add(
    session: AsyncSession, user: User, body: dict[str, Any]
) -> dict[str, Any]:
    """B4 (AT1): To-dos › Add To-do with optional "Add reminder" time."""
    text = body.get("text")
    if not isinstance(text, str) or not text.strip():
        raise ApiError("no_text")
    validate_text(text, "invalid_arguments")
    reminder_id = None
    if body.get("time") not in (None, ""):
        reminder = await reminders_add(
            session, user, {"text": text, "time": body["time"]}
        )
        reminder_id = reminder["reminder"]["id"]
    note = TodoNote(
        id="Td" + uuid.uuid4().hex[:10].upper(),
        user_id=user.id,
        text=text.strip(),
        created_us=max(await now_us(session), await latest_saved_us(session, user) + 1),
        reminder_id=reminder_id,
    )
    session.add(note)
    await session.commit()
    return {"id": note.id}


async def drop_note(session: AsyncSession, note: TodoNote) -> None:
    if note.reminder_id:
        reminder = await session.get(Reminder, note.reminder_id)
        if reminder is not None:
            reminder.deleted = True
            session.add(reminder)
    await session.delete(note)


async def ui_todo_update(
    session: AsyncSession, user: User, body: dict[str, Any]
) -> dict[str, Any]:
    """Complete / reopen (``completed``) or clear (``clear: true``) a free-text to-do."""
    ident = body.get("id")
    note = (
        await session.get(TodoNote, ident) if isinstance(ident, str) and ident else None
    )
    if note is None or note.user_id != user.id:
        raise ApiError("not_found")
    completed = body.get("completed")
    if body.get("clear") is True:
        await drop_note(session, note)
    elif isinstance(completed, bool):
        note.completed_us = (
            (note.completed_us or await now_us(session)) if completed else None
        )
        session.add(note)
    else:
        raise ApiError("invalid_arguments")
    await session.commit()
    return {}


CLEANUP_SCOPES = {
    "move_to_saved": ("3", "7", "15", "all"),
    "complete": ("all", "overdue", "overdue_30"),
    "clear": ("all", "in_progress", "completed"),
    "remove_deleted": ("all",),
}


async def ui_todo_cleanup(
    session: AsyncSession, user: User, body: dict[str, Any]
) -> dict[str, Any]:
    """B4 (AT4): To-dos › Clean up actions, applied to every matching to-do."""
    action, scope = body.get("action"), str(body.get("scope", "all"))
    if action not in CLEANUP_SCOPES or scope not in CLEANUP_SCOPES[action]:
        raise ApiError("invalid_arguments")
    now = await now_us(session)
    by_message, by_id = await reminder_due(session, user)
    rows = await saved_rows(session, user, None, "todo")
    notes = await note_rows(session, user, None)
    changed = 0

    def overdue(due: int) -> bool:
        limit = now // 1_000_000 - (30 * 86400 if scope == "overdue_30" else 0)
        return bool(due) and due <= limit

    for row in rows:
        due = by_message.get((row.channel_id, row.ts), 0)
        done = row.completed_us is not None
        if action == "move_to_saved":
            if scope != "all" and row.created_us < now - int(scope) * 86_400_000_000:
                continue
            row.todo, row.completed_us = False, None
        elif action == "complete":
            if done or (scope != "all" and not overdue(due)):
                continue
            row.completed_us = now
        elif action == "clear":
            if (scope == "in_progress" and done) or (scope == "completed" and not done):
                continue
            await session.delete(row)
            changed += 1
            continue
        else:
            message = await session.get(Message, (row.channel_id, row.ts))
            if (
                message is not None
                and not message.deleted
                and await accessible(session, user, row.channel_id)
            ):
                continue
            await session.delete(row)
            changed += 1
            continue
        session.add(row)
        changed += 1
    for note in notes:
        done = note.completed_us is not None
        if action == "complete" and not done:
            if scope != "all" and not overdue(by_id.get(note.reminder_id or "", 0)):
                continue
            note.completed_us = now
            session.add(note)
            changed += 1
        elif action == "clear" and not (
            (scope == "in_progress" and done) or (scope == "completed" and not done)
        ):
            await drop_note(session, note)
            changed += 1
    await session.commit()
    return {"changed": changed}


async def ui_saved_state(
    session: AsyncSession, user: User, body: dict[str, Any]
) -> dict[str, Any]:
    channel_id, ts = item_args(body)
    completed, todo = body.get("completed"), body.get("todo")
    # Batch 6: "todo" moves the item between the To-dos and Saved views.
    if completed is None and todo is None:
        raise ApiError("invalid_arguments")
    if any(
        value is not None and not isinstance(value, bool) for value in (completed, todo)
    ):
        raise ApiError("invalid_arguments")
    row = await session.get(SavedItem, (user.id, channel_id, ts))
    if row is None:
        raise ApiError("not_starred")
    if isinstance(todo, bool):
        row.todo = todo
    if completed is True and row.completed_us is None:
        row.completed_us = await now_us(session)
    elif completed is False:
        row.completed_us = None
    session.add(row)
    await session.commit()
    return {}


# Pins ----------------------------------------------------------------------


async def pin_target(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> tuple[Channel, int]:
    channel_id, ts = item_args(args)
    channel = await require_channel(
        session, user, {"channel": channel_id}, "not_in_channel", lock=True
    )
    if channel.is_archived:
        raise ApiError("is_archived")
    return channel, ts


async def pins_add(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    channel, ts = await pin_target(session, user, args)
    await live_message(session, channel.id, ts)
    if await session.get(Pin, (channel.id, ts)) is not None:
        raise ApiError("already_pinned")
    session.add(
        Pin(
            channel_id=channel.id,
            ts=ts,
            user_id=user.id,
            created_us=await now_us(session),
        )
    )
    await session.commit()
    return {}


async def pins_remove(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    channel, ts = await pin_target(session, user, args)
    row = await session.get(Pin, (channel.id, ts))
    if row is None:
        raise ApiError("no_pin")
    await session.delete(row)
    await session.commit()
    return {}


async def pins_list(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    channel = await visible_channel(session, user, args)
    rows = (
        await session.exec(
            select(Pin, Message)
            .join(
                Message,
                (col(Message.channel_id) == col(Pin.channel_id))
                & (col(Message.ts) == col(Pin.ts)),
            )
            .where(Pin.channel_id == channel.id, ~col(Message.deleted))
            .order_by(col(Pin.created_us).desc())
        )
    ).all()
    items = []
    for pin, row in rows:
        message = (await message_objects(session, channel.id, [row]))[0]
        message["permalink"] = await permalink(session, channel.id, row.ts)
        items.append(
            {
                "type": "message",
                "created": pin.created_us // 1_000_000,
                "created_by": pin.user_id,
                "channel": channel.id,
                "message": message,
            }
        )
    return {"items": items}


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


# Reminders -----------------------------------------------------------------

WEEKDAYS = (
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
)
UNITS = {
    "sec": 1,
    "second": 1,
    "min": 60,
    "minute": 60,
    "hr": 3600,
    "hour": 3600,
    "day": 86400,
    "week": 604800,
}


def parse_time(value: Any, now_s: int, tz_offset: int) -> int:
    """Unix time, seconds-from-now (<= 24h), or simple natural language."""
    if isinstance(value, bool):
        raise ApiError("cannot_parse")
    if isinstance(value, (int, float)):
        number = int(value)
        return now_s + number if number <= 86400 else number
    if not isinstance(value, str):
        raise ApiError("cannot_parse")
    text = value.strip().lower()
    if re.fullmatch(r"[0-9]+(\.[0-9]+)?", text):
        return parse_time(float(text), now_s, tz_offset)
    match = re.fullmatch(
        r"in (a|an|[0-9]+) (sec|second|min|minute|hr|hour|day|week)s?", text
    )
    if match:
        amount = 1 if match.group(1) in ("a", "an") else int(match.group(1))
        return now_s + amount * UNITS[match.group(2)]
    local = datetime.fromtimestamp(now_s + tz_offset, UTC)
    if text == "tomorrow":
        day = (local + timedelta(days=1)).replace(
            hour=9, minute=0, second=0, microsecond=0
        )
        return int(day.timestamp()) - tz_offset
    match = re.fullmatch(
        r"(tomorrow |(?:next )?(%s) )?at ([0-9]{1,2})(?::([0-9]{2}))? ?(am|pm)?( tomorrow)?"
        % "|".join(WEEKDAYS),
        text,
    )
    if match:
        hour, minute = int(match.group(3)), int(match.group(4) or 0)
        if match.group(5) == "pm" and hour < 12:
            hour += 12
        if match.group(5) == "am" and hour == 12:
            hour = 0
        if hour > 23 or minute > 59:
            raise ApiError("cannot_parse")
        day = local.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if match.group(2):
            # Next occurrence of that weekday, never today (Slack's "Monday at 9:00 AM").
            ahead = (WEEKDAYS.index(match.group(2)) - local.weekday()) % 7 or 7
            day += timedelta(days=ahead)
        elif match.group(1) or match.group(6):
            day += timedelta(days=1)
        elif day <= local:
            day += timedelta(days=1)
        return int(day.timestamp()) - tz_offset
    raise ApiError("cannot_parse")


async def reminder_object(session: AsyncSession, row: Reminder) -> dict[str, Any]:
    result: dict[str, Any] = {
        "id": row.id,
        "creator": row.creator,
        "user": row.user_id,
        "text": row.text,
        "recurring": False,
        "time": row.time,
        "complete_ts": row.complete_ts,
    }
    if row.channel_id is not None and row.message_ts is not None:
        result.update(
            channel=row.channel_id,
            ts=make_ts(row.message_ts, None),
            permalink=await permalink(session, row.channel_id, row.message_ts),
        )
    return result


async def owned_reminder(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> Reminder:
    ident = args.get("reminder")
    if not isinstance(ident, str) or not ident:
        raise ApiError("not_found")
    validate_text(ident, "not_found")
    row = await session.get(Reminder, ident, with_for_update=True)
    if row is None or row.deleted or row.user_id != user.id:
        raise ApiError("not_found")
    return row


async def reminders_add(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    text, when = args.get("text"), args.get("time")
    if not isinstance(text, str) or not text.strip():
        raise ApiError("no_text")
    validate_text(text, "invalid_arguments")
    if when is None or when == "":
        raise ApiError("cannot_parse")
    target = args.get("user", user.id)
    if target != user.id:
        raise ApiError("cannot_add_others")
    from chatter.scheduling import lock_clock

    clock = await lock_clock(session)
    now = int(clock.value)
    at = parse_time(when, now // 1_000_000, user.tz_offset)
    if at * 1_000_000 <= now:
        raise ApiError("time_in_past")
    channel_id, message_ts = None, None
    if args.get("channel") or args.get("ts"):
        channel_id, message_ts = item_args(
            {"channel": args.get("channel"), "timestamp": args.get("ts")}
        )
        await visible_channel(session, user, {"channel": channel_id})
        await live_message(session, channel_id, message_ts)
    row = Reminder(
        id="Rm" + uuid.uuid4().hex[:10].upper(),
        user_id=user.id,
        creator=user.id,
        text=text.strip(),
        time=at,
        channel_id=channel_id,
        message_ts=message_ts,
        created_us=now,
    )
    session.add(row)
    await session.commit()
    return {"reminder": await reminder_object(session, row)}


async def reminders_list(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    rows = (
        await session.exec(
            select(Reminder)
            .where(Reminder.user_id == user.id, ~col(Reminder.deleted))
            .order_by(col(Reminder.time), Reminder.id)
        )
    ).all()
    return {"reminders": [await reminder_object(session, row) for row in rows]}


async def ui_reminders(session: AsyncSession, user: User) -> dict[str, Any]:
    """B4 (AT6): reminders.list plus the reminded message's text for To-dos rows."""
    reminders = (await reminders_list(session, user, {}))["reminders"]
    for reminder in reminders:
        if "channel" in reminder:
            message = (
                await message_item(
                    session,
                    user,
                    reminder["channel"],
                    timestamp_value(reminder["ts"], "message_not_found"),
                )
            )["message"]
            reminder["message"] = {
                key: message[key]
                for key in ("user", "text", "thread_ts", "unavailable")
                if key in message
            }
    return {"reminders": reminders}


async def reminders_info(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    return {
        "reminder": await reminder_object(
            session, await owned_reminder(session, user, args)
        )
    }


async def reminders_complete(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    row = await owned_reminder(session, user, args)
    if row.complete_ts == 0:
        row.complete_ts = await now_us(session) // 1_000_000
        session.add(row)
        await session.commit()
    return {}


async def reminders_delete(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    row = await owned_reminder(session, user, args)
    row.deleted = True
    session.add(row)
    await session.commit()
    return {}


async def ui_reminder_reschedule(
    session: AsyncSession, user: User, body: dict[str, Any]
) -> dict[str, Any]:
    from chatter.scheduling import lock_clock

    clock = await lock_clock(session)
    row = await owned_reminder(session, user, body)
    now = int(clock.value)
    at = parse_time(body.get("time"), now // 1_000_000, user.tz_offset)
    if at * 1_000_000 <= now:
        raise ApiError("time_in_past")
    row.time, row.fired, row.complete_ts = at, False, 0
    session.add(row)
    await session.commit()
    return {"reminder": await reminder_object(session, row)}


async def slackbot(session: AsyncSession) -> User:
    bot = await session.get(User, SLACKBOT)
    if bot is None:
        bot = User(
            id=SLACKBOT,
            name="slackbot",
            real_name="Slackbot",
            display_name="Slackbot",
            is_bot=True,
        )
        session.add(bot)
        await session.flush()
    return bot


async def deliver_reminders(session: AsyncSession, clock_us: int) -> None:
    """Fire each due, live, incomplete reminder once; caller holds the clock lock."""
    rows = (
        await session.exec(
            select(Reminder)
            .where(
                ~col(Reminder.deleted),
                ~col(Reminder.fired),
                Reminder.complete_ts == 0,
                Reminder.time <= clock_us // 1_000_000,
            )
            .order_by(col(Reminder.time), Reminder.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).all()
    for row in rows:
        row.fired = True
        session.add(row)
        owner = await session.get(User, row.user_id)
        if owner is None or owner.deleted:
            continue
        bot = await slackbot(session)
        text = row.text.rstrip()
        body = f"Reminder: {text}" + ("" if text[-1:] in ".!?" else ".")
        if row.channel_id is not None and row.message_ts is not None:
            body += "\n" + await permalink(session, row.channel_id, row.message_ts)
        try:
            async with session.begin_nested():
                dm = await conversations_open(
                    session, bot, {"users": owner.id}, commit=False
                )
                await chat_post_message(
                    session,
                    bot,
                    {"channel": dm["channel"]["id"], "text": body},
                    commit=False,
                )
        except ApiError:
            pass
    await session.flush()


METHODS = {
    "stars.add": stars_add,
    "stars.remove": stars_remove,
    "stars.list": stars_list,
    "pins.add": pins_add,
    "pins.remove": pins_remove,
    "pins.list": pins_list,
    "reminders.add": reminders_add,
    "reminders.list": reminders_list,
    "reminders.info": reminders_info,
    "reminders.complete": reminders_complete,
    "reminders.delete": reminders_delete,
}


def register_ui_routes(app: FastAPI) -> None:
    @app.get("/ui/saved")
    @app.get("/ui/reminders")
    @app.post("/ui/saved-state")
    @app.post("/ui/reminder-reschedule")
    @app.post("/ui/todo-add")
    @app.post("/ui/todo-update")
    @app.post("/ui/todo-cleanup")
    async def saved_views(request: Request) -> dict[str, object]:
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
                if request.url.path == "/ui/reminders":
                    return {"ok": True, **await ui_reminders(session, user)}
                if request.method == "GET":
                    state = request.query_params.get("state", "in_progress")
                    kind = request.query_params.get("kind", "all")
                    return {"ok": True, **await ui_saved(session, user, state, kind)}
                try:
                    body = await request.json()
                except ValueError:
                    raise ApiError("invalid_arguments") from None
                if not isinstance(body, dict):
                    raise ApiError("invalid_arguments")
                if request.url.path == "/ui/saved-state":
                    return {"ok": True, **await ui_saved_state(session, user, body)}
                b4_routes = {
                    "/ui/todo-add": ui_todo_add,
                    "/ui/todo-update": ui_todo_update,
                    "/ui/todo-cleanup": ui_todo_cleanup,
                }
                if request.url.path in b4_routes:
                    return {
                        "ok": True,
                        **await b4_routes[request.url.path](session, user, body),
                    }
                return {"ok": True, **await ui_reminder_reschedule(session, user, body)}
            except ApiError as exc:
                await session.rollback()
                return {"ok": False, "error": exc.code, **exc.fields}
