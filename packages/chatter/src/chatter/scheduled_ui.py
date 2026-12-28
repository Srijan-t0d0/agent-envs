"""Private, transactional scheduling and persisted editing workflows."""

import copy
import re
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from chatter import compose_drafts, drafts
from chatter.conversations import (
    chat_post_message,
    conversations_open,
    validate_post_message,
)
from chatter.forwarding import lock_channels, resolve_delivery_link
from chatter.models import (
    Channel,
    ComposeDraft,
    Draft,
    Member,
    ScheduledMessage,
    User,
    WorldMeta,
)
from chatter.scheduling import (
    enqueue,
    lock_clock,
    pending_projection,
    validate_schedule_time,
)
from chatter.wire import ApiError, make_ts


def local_time(user: User, args: dict[str, Any]) -> int:
    date, time = args.get("date"), args.get("time")
    if (
        not isinstance(date, str)
        or not isinstance(time, str)
        or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date)
        or not re.fullmatch(r"\d{2}:\d{2}", time)
    ):
        raise ApiError("invalid_arguments")
    try:
        naive = datetime.strptime(date + " " + time, "%Y-%m-%d %H:%M")
        zone = ZoneInfo(user.tz)
        local = naive.replace(tzinfo=zone, fold=0)
        utc = local.astimezone(UTC)
        if utc.astimezone(zone).replace(tzinfo=None) != naive:
            raise ApiError("invalid_time")
        return int((utc - datetime(1970, 1, 1, tzinfo=UTC)).total_seconds())
    except (ValueError, OverflowError, ZoneInfoNotFoundError):
        raise ApiError("invalid_arguments") from None


def revision(args: dict[str, Any], key: str = "revision") -> int:
    value = args.get(key)
    if type(value) is not int or value < 0 or value >= 2**63 - 1:
        raise ApiError("invalid_arguments")
    return value


def body_args(
    channel: str, text: str, blocks: list[dict[str, Any]] | None, thread: str = ""
) -> dict[str, Any]:
    args: dict[str, Any] = {"channel": channel}
    if bool(blocks):
        args["blocks"] = blocks
    else:
        args["text"] = text
        if blocks is not None:
            args["blocks"] = blocks
    if thread:
        args["thread_ts"] = thread
    return args


async def queue_row(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> ScheduledMessage:
    ident = compose_drafts.draft_id(args.get("id"))
    expected = revision(args)
    row = (
        await session.exec(
            select(ScheduledMessage)
            .where(
                ScheduledMessage.id == ident,
                ScheduledMessage.user_id == user.id,
                ScheduledMessage.origin == "ui",
                col(ScheduledMessage.status).in_(("pending", "failed")),
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).first()
    if row is None:
        raise ApiError("scheduled_not_found")
    if row.revision != expected:
        raise ApiError("scheduled_conflict", scheduled=pending_projection(row))
    return row


def check_working(
    row: ScheduledMessage,
    draft: ComposeDraft | None,
    expected: int,
    *,
    check_schedule: bool = True,
) -> ComposeDraft:
    current = compose_drafts.projection(row.id, draft)
    if (
        draft is None
        or draft.scheduled_id != row.id
        or draft.deleted
        or draft.revision != expected
    ):
        raise ApiError("draft_conflict", draft=current)
    if check_schedule and draft.scheduled_revision != row.revision:
        raise ApiError("scheduled_conflict", scheduled=pending_projection(row))
    return draft


def clear_working(draft: ComposeDraft) -> None:
    draft.text = ""
    draft.blocks = None
    draft.deleted = True
    draft.scheduled_id = None
    draft.scheduled_revision = None
    draft.thread_ts = ""
    draft.message_link = None
    draft.revision += 1


def detach_working(draft: ComposeDraft) -> None:
    draft.scheduled_id = None
    draft.scheduled_revision = None
    draft.revision += 1


async def resolve_compose(
    session: AsyncSession, user: User, draft: ComposeDraft
) -> tuple[str, Any]:
    from chatter.ui import locked_group

    data = compose_drafts.projection(draft.id, draft)
    await compose_drafts.validate_target(session, user, data)
    if draft.message_link is not None:
        if draft.users or not draft.channel or draft.name.strip():
            raise ApiError("invalid_arguments")
        target = await session.get(Channel, draft.channel)
        member = await session.get(Member, (draft.channel, user.id))
        if target is None or member is None:
            raise ApiError("channel_not_found")
        if target.kind not in ("channel", "im"):
            raise ApiError("invalid_channel_type")
    if not draft.channel and not draft.users:
        raise ApiError("invalid_arguments")
    channel = draft.channel
    if draft.users:
        opened = await conversations_open(
            session, user, {"users": ",".join(draft.users)}, commit=False
        )
        channel = opened["channel"]["id"]
    group = None
    if draft.name.strip():
        group = await locked_group(
            session, user, channel, draft.name, draft.expected_name, only_if_empty=True
        )
    return channel, group


async def apply_group(session: AsyncSession, user: User, group: Any) -> None:
    if group is not None:
        from chatter.ui import update_group_name

        await update_group_name(session, user, *group)


async def remember_custom_time(
    session: AsyncSession, user: User, args: dict[str, Any], post_at: int
) -> None:
    remember = args.get("remember_time", False)
    if type(remember) is not bool:
        raise ApiError("invalid_arguments")
    if not remember:
        return
    key = f"recent_custom_time:{user.id}"
    recent = await session.get(WorldMeta, key, populate_existing=True)
    if recent is None:
        session.add(WorldMeta(key=key, value=str(post_at)))
    else:
        recent.value = str(post_at)


async def available_destinations(session: AsyncSession, user: User) -> set[str]:
    return set(
        (
            await session.exec(
                select(Channel.id)
                .join(Member, Member.channel_id == Channel.id)
                .where(Member.user_id == user.id, ~col(Channel.is_archived))
            )
        ).all()
    )


async def list_scheduled(session: AsyncSession, user: User) -> dict[str, Any]:
    rows = (
        await session.exec(
            select(ScheduledMessage)
            .where(
                ScheduledMessage.user_id == user.id,
                ScheduledMessage.origin == "ui",
                col(ScheduledMessage.status).in_(("pending", "failed")),
            )
            .order_by(col(ScheduledMessage.post_at), ScheduledMessage.id)
        )
    ).all()
    clock = await session.get(WorldMeta, "clock_us")
    assert clock is not None
    recent = await session.get(
        WorldMeta, f"recent_custom_time:{user.id}", populate_existing=True
    )
    available = await available_destinations(session, user)
    working = {
        draft.scheduled_id: draft
        for draft in (
            await session.exec(
                select(ComposeDraft).where(
                    ComposeDraft.user_id == user.id,
                    ~col(ComposeDraft.deleted),
                    col(ComposeDraft.scheduled_id).in_([row.id for row in rows]),
                )
            )
        ).all()
    }
    messages = []
    for row in rows:
        item = pending_projection(row)
        draft = working.get(row.id)
        if row.channel_id not in available and draft is not None:
            item.update(
                text=draft.text,
                author_text=draft.text,
                blocks=draft.blocks,
                message_link=compose_drafts.projection(draft.id, draft)["message_link"],
            )
        item["destination_available"] = row.channel_id in available
        messages.append(item)
    return {
        "messages": messages,
        "recent_custom_time": int(recent.value) if recent else None,
        "world_time": int(clock.value) // 1_000_000,
        "timezone": {"name": user.tz, "label": user.tz_label, "offset": user.tz_offset},
    }


async def draft_schedule(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    expected, when = revision(args), local_time(user, args)
    await lock_clock(session)
    channel, thread = await drafts.target(session, user, args, lock=True)
    draft = await session.get(Draft, (user.id, channel, thread), populate_existing=True)
    current = drafts.projection(channel, thread, draft)
    if draft is None or draft.revision != expected:
        raise ApiError("draft_conflict", draft=current)
    message = body_args(channel, draft.text, draft.blocks, thread)
    row = await enqueue(
        session, user, {**message, "post_at": when}, origin="ui", author_text=draft.text
    )
    await remember_custom_time(session, user, args, when)
    draft.text, draft.blocks = "", None
    draft.revision += 1
    await session.commit()
    return {
        "scheduled": pending_projection(row),
        "draft": drafts.projection(channel, thread, draft),
    }


async def compose_schedule(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    ident, expected, when = (
        compose_drafts.draft_id(args.get("id")),
        revision(args),
        local_time(user, args),
    )
    await lock_clock(session)
    draft = await compose_drafts.locked(session, user, ident)
    if (
        draft is None
        or draft.revision != expected
        or draft.deleted
        or draft.scheduled_id is not None
    ):
        raise ApiError("draft_conflict", draft=compose_drafts.projection(ident, draft))
    channel, group = await resolve_compose(session, user, draft)
    message = body_args(
        channel,
        draft.text,
        draft.blocks,
        draft.thread_ts if channel == draft.channel else "",
    )
    row = await enqueue(
        session,
        user,
        {**message, "post_at": when},
        origin="ui",
        private_id=ident,
        author_text=draft.text,
        trusted_message_link=copy.deepcopy(draft.message_link),
    )
    await remember_custom_time(session, user, args, when)
    await apply_group(session, user, group)
    clear_working(draft)
    draft.scheduled_id, draft.scheduled_revision = row.id, row.revision
    await session.commit()
    return {
        "scheduled": pending_projection(row),
        "draft": compose_drafts.projection(ident, draft),
        "channel": channel,
    }


async def edit(
    session: AsyncSession, user: User, row: ScheduledMessage
) -> dict[str, Any]:
    draft = await compose_drafts.locked(session, user, row.id)
    before = compose_drafts.projection(row.id, draft)
    if (
        draft is not None
        and draft.scheduled_id != row.id
        and not (row.status == "failed" and draft.scheduled_id is None)
    ):
        raise ApiError("draft_conflict", draft=before)
    restore = draft is None or draft.deleted
    if draft is None:
        draft = ComposeDraft(user_id=user.id, id=row.id)
    if restore:
        draft.users, draft.channel, draft.name, draft.expected_name = (
            [],
            row.channel_id,
            "",
            "",
        )
        draft.text, draft.blocks = (
            row.author_text if row.author_text is not None else row.text,
            row.blocks,
        )
        draft.thread_ts = (
            make_ts(row.thread_ts, None) if row.thread_ts is not None else ""
        )
    if draft.channel and draft.channel not in await available_destinations(
        session, user
    ):
        draft.users, draft.channel, draft.thread_ts = [], "", ""
        draft.name, draft.expected_name = "", ""
    if restore:
        draft.message_link = copy.deepcopy(row.message_link)
    draft.deleted = False
    draft.scheduled_id = row.id
    draft.scheduled_revision = row.revision
    if compose_drafts.projection(row.id, draft) != before:
        draft.revision += 1
        session.add(draft)
        await session.commit()
    return {
        "scheduled": pending_projection(row),
        "draft": compose_drafts.projection(row.id, draft),
    }


async def update(
    session: AsyncSession, user: User, row: ScheduledMessage, args: dict[str, Any]
) -> dict[str, Any]:
    draft = check_working(
        row,
        await compose_drafts.locked(session, user, row.id),
        revision(args, "draft_revision"),
    )
    channel, group = await resolve_compose(session, user, draft)
    message = body_args(
        channel,
        draft.text,
        draft.blocks,
        draft.thread_ts if channel == draft.channel else "",
    )
    target, text, blocks, thread = await validate_post_message(session, user, message)
    clock = await session.get(WorldMeta, "clock_us")
    assert clock is not None
    if row.status != "failed":
        await validate_schedule_time(
            session, target.id, row.post_at, int(clock.value), exclude_id=row.id
        )
    row.channel_id, row.text, row.blocks, row.thread_ts = (
        target.id,
        text,
        blocks,
        thread,
    )
    row.author_text = draft.text
    row.message_link = copy.deepcopy(draft.message_link)
    row.revision += 1
    await apply_group(session, user, group)
    clear_working(draft)
    draft.scheduled_id, draft.scheduled_revision = row.id, row.revision
    await session.commit()
    return {
        "scheduled": pending_projection(row),
        "draft": compose_drafts.projection(row.id, draft),
    }


async def reschedule(
    session: AsyncSession, user: User, row: ScheduledMessage, args: dict[str, Any]
) -> dict[str, Any]:
    when = local_time(user, args)
    await validate_post_message(
        session,
        user,
        body_args(
            row.channel_id,
            row.text,
            row.blocks,
            make_ts(row.thread_ts, None) if row.thread_ts is not None else "",
        ),
    )
    clock = await session.get(WorldMeta, "clock_us")
    assert clock is not None
    await validate_schedule_time(
        session, row.channel_id, when, int(clock.value), exclude_id=row.id
    )
    await remember_custom_time(session, user, args, when)
    row.post_at = when
    row.status, row.error = "pending", None
    row.revision += 1
    await session.commit()
    return {"scheduled": pending_projection(row)}


async def send(
    session: AsyncSession, user: User, row: ScheduledMessage, args: dict[str, Any]
) -> dict[str, Any]:
    draft = await compose_drafts.locked(session, user, row.id)
    group = None
    if "draft_revision" in args:
        draft = check_working(row, draft, revision(args, "draft_revision"))
        channel, group = await resolve_compose(session, user, draft)
        message = body_args(
            channel,
            draft.text,
            draft.blocks,
            draft.thread_ts if channel == draft.channel else "",
        )
    else:
        message = body_args(
            row.channel_id,
            row.text,
            row.blocks,
            make_ts(row.thread_ts, None) if row.thread_ts is not None else "",
        )
    source_link = (
        draft.message_link
        if "draft_revision" in args and draft is not None
        else row.message_link
    )
    link, snapshot = (None, None)
    if source_link is not None:
        await lock_channels(
            session, {message["channel"], source_link["source_channel"]}
        )
        link, snapshot = await resolve_delivery_link(session, user, source_link)
    result = await chat_post_message(
        session,
        user,
        message,
        commit=False,
        trusted_snapshot=snapshot,
        trusted_message_link=link,
        display=True,
    )
    await apply_group(session, user, group)
    extra = {}
    if draft is not None and draft.scheduled_id == row.id:
        if "draft_revision" in args:
            clear_working(draft)
        else:
            compose_drafts.finish_after_delivery(draft, row)
        extra["draft"] = compose_drafts.projection(row.id, draft)
    row.status, row.posted_ts = "sent", int(result["ts"].replace(".", ""))
    row.text, row.blocks, row.author_text = "", None, None
    row.message_link = None
    row.revision += 1
    await session.commit()
    return {**result, **extra}


async def cancel(
    session: AsyncSession, user: User, row: ScheduledMessage, args: dict[str, Any]
) -> dict[str, Any]:
    draft = await compose_drafts.locked(session, user, row.id)
    detached_failure = (
        row.status == "failed" and draft is not None and draft.scheduled_id is None
    )
    if draft is not None and draft.scheduled_id != row.id and not detached_failure:
        raise ApiError("draft_conflict", draft=compose_drafts.projection(row.id, draft))
    if "draft_revision" in args:
        expected = revision(args, "draft_revision")
        if detached_failure:
            if draft is None or draft.revision != expected:
                raise ApiError(
                    "draft_conflict", draft=compose_drafts.projection(row.id, draft)
                )
        else:
            check_working(row, draft, expected, check_schedule=False)
    restore = draft is None or draft.deleted
    if draft is None:
        draft = ComposeDraft(user_id=user.id, id=row.id)
    if restore:
        draft.users, draft.channel, draft.name, draft.expected_name = (
            [],
            row.channel_id,
            "",
            "",
        )
        draft.text, draft.blocks = (
            row.author_text if row.author_text is not None else row.text,
            row.blocks,
        )
        draft.thread_ts = (
            make_ts(row.thread_ts, None) if row.thread_ts is not None else ""
        )
    if draft.channel and draft.channel not in await available_destinations(
        session, user
    ):
        draft.users, draft.channel, draft.thread_ts = [], "", ""
        draft.name, draft.expected_name = "", ""
    if restore:
        draft.message_link = copy.deepcopy(row.message_link)
    draft.deleted = False
    detach_working(draft)
    draft.updated_us = await drafts.stamp(session, user)
    session.add(draft)
    row.status, row.text, row.blocks, row.author_text = "cancelled", "", None, None
    row.message_link = None
    row.revision += 1
    await session.commit()
    return {"draft": compose_drafts.projection(row.id, draft)}


async def delete(
    session: AsyncSession, user: User, row: ScheduledMessage
) -> dict[str, Any]:
    draft = await compose_drafts.locked(session, user, row.id)
    if draft is not None and draft.scheduled_id == row.id:
        clear_working(draft)
    row.status, row.text, row.blocks, row.author_text = "cancelled", "", None, None
    row.message_link = None
    row.revision += 1
    await session.commit()
    return {}


async def action(
    session: AsyncSession, user: User, name: str, args: dict[str, Any]
) -> dict[str, Any]:
    await lock_clock(session)
    row = await queue_row(session, user, args)
    if name == "edit":
        return await edit(session, user, row)
    if name == "update":
        return await update(session, user, row, args)
    if name == "reschedule":
        return await reschedule(session, user, row, args)
    if name == "send":
        return await send(session, user, row, args)
    if name == "cancel":
        return await cancel(session, user, row, args)
    if name == "delete":
        return await delete(session, user, row)
    raise ApiError("invalid_arguments")
