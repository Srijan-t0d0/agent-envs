"""Focused scheduling tests against disposable worlds only."""

import asyncio
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import create_engine
from sqlmodel import Session, select

from chatter.api import create_app
from chatter.models import (
    Channel,
    Member,
    Message,
    ScheduledMessage,
    Token,
    User,
    WorldMeta,
)
from chatter.conversations import require_channel
from chatter.scheduling import advance_clock, delete_scheduled, enqueue
from chatter.seed import CLOCK_US
from chatter.wire import ApiError

NOW = CLOCK_US // 1_000_000
CHANNEL = "C0000GEN"


def test_scheduling_lifecycle_and_isolation(world_url: str) -> None:
    async def run() -> None:
        app = create_app(world_url)
        engine = create_engine(world_url)
        try:
            with Session(engine) as sync:
                sync.add(Token(token="second-token", user_id="U0000ANA"))
                sync.commit()
            async with (
                app.router.lifespan_context(app),
                httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=app),
                    base_url="http://test",
                    headers={"Authorization": "Bearer xoxp-ana"},
                ) as client,
            ):

                async def call(method, **args):
                    return (await client.post("/api/" + method, json=args)).json()

                parent = (await call("chat.postMessage", channel=CHANNEL, text="root"))[
                    "ts"
                ]
                blocks = [
                    {
                        "type": "rich_text",
                        "elements": [
                            {
                                "type": "rich_text_section",
                                "elements": [{"type": "text", "text": "rich"}],
                            }
                        ],
                    }
                ]
                scheduled = await call(
                    "chat.scheduleMessage",
                    channel=CHANNEL,
                    post_at=NOW + 120,
                    thread_ts=parent,
                    blocks=blocks,
                )
                assert scheduled["ok"] and "ts" not in scheduled["message"]
                assert scheduled["message"]["type"] == "delayed_message"
                ident = scheduled["scheduled_message_id"]
                with Session(engine) as sync:
                    assert not sync.exec(
                        select(Message).where(Message.text == "rich")
                    ).all()
                async with app.state.sessions() as session:
                    user = await session.get(User, "U0000ANA")
                    await enqueue(
                        session,
                        user,
                        {"channel": CHANNEL, "post_at": NOW + 120, "text": "private"},
                        origin="ui",
                        private_id=str(uuid4()),
                        commit=True,
                    )
                listed = await call("chat.scheduledMessages.list")
                assert [r["id"] for r in listed["scheduled_messages"]] == [ident]
                other = await client.post(
                    "/api/chat.scheduledMessages.list",
                    json={},
                    headers={"Authorization": "Bearer second-token"},
                )
                assert other.json()["scheduled_messages"] == []
                other = await client.post(
                    "/api/chat.deleteScheduledMessage",
                    json={"channel": CHANNEL, "scheduled_message_id": ident},
                    headers={"Authorization": "Bearer second-token"},
                )
                assert other.json()["error"] == "invalid_scheduled_message_id"
                assert (
                    await call(
                        "chat.deleteScheduledMessage",
                        channel="wrong",
                        scheduled_message_id=ident,
                    )
                )["error"] == "invalid_scheduled_message_id"
                async with app.state.sessions() as session:
                    await advance_clock(session, 60)
                assert (
                    await call(
                        "chat.deleteScheduledMessage",
                        channel=CHANNEL,
                        scheduled_message_id=ident,
                    )
                )["error"] == "invalid_scheduled_message_id"

                # Both advances serialize on the clock.
                async def drain(seconds):
                    async with app.state.sessions() as session:
                        await advance_clock(session, seconds)

                await asyncio.gather(drain(60), drain(0))
                async with app.state.sessions() as session:
                    await advance_clock(session, 0)
                with Session(engine) as sync:
                    messages = sync.exec(
                        select(Message).where(Message.text.in_(["rich", "private"]))
                    ).all()
                    assert len(messages) == 2
                    rich = next(m for m in messages if m.text == "rich")
                    assert rich.blocks == blocks and rich.thread_ts == int(
                        parent.replace(".", "")
                    )
                    rows = sync.exec(select(ScheduledMessage)).all()
                    assert all(row.status == "sent" and row.posted_ts for row in rows)
                assert (await call("chat.scheduledMessages.list"))[
                    "scheduled_messages"
                ] == []
        finally:
            engine.dispose()

    asyncio.run(run())


def test_validation_rate_pagination_and_cancel(world_url: str) -> None:
    async def run() -> None:
        app = create_app(world_url)
        engine = create_engine(world_url)
        try:
            async with (
                app.router.lifespan_context(app),
                httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=app),
                    base_url="http://test",
                    headers={"Authorization": "Bearer xoxp-ana"},
                ) as client,
            ):

                async def call(method, **args):
                    return (await client.post("/api/" + method, json=args)).json()

                async def schedule(at, **args):
                    return await call(
                        "chat.scheduleMessage",
                        channel=CHANNEL,
                        post_at=at,
                        text="test",
                        **args,
                    )

                assert (await schedule(NOW))["error"] == "time_in_past"
                assert (await schedule(NOW + 120 * 86400 + 1))[
                    "error"
                ] == "time_too_far"
                assert (await schedule(True))["error"] == "invalid_time"
                assert (await schedule(1.5))["error"] == "invalid_time"
                assert (
                    await call(
                        "chat.scheduleMessage",
                        channel="missing",
                        post_at=NOW + 200,
                        text="x",
                    )
                )["error"] == "channel_not_found"
                assert (
                    await call(
                        "chat.scheduleMessage", channel=CHANNEL, post_at=NOW + 200
                    )
                )["error"] == "no_text"
                assert (await schedule(NOW + 200, metadata={}))[
                    "error"
                ] == "invalid_arguments"
                with Session(engine) as sync:
                    assert not sync.exec(select(ScheduledMessage)).all()
                for i in range(30):
                    assert (await schedule(NOW + 299 + i))["ok"]
                assert (await schedule(NOW + 301))["error"] == "restricted_too_many"
                outside = await schedule(NOW + 599)
                assert outside["ok"]
                assert (await schedule(NOW + 120 * 86400))["ok"]
                listed = await call(
                    "chat.scheduledMessages.list",
                    limit=10,
                    oldest=NOW + 299,
                    latest=NOW + 599,
                )
                found = listed["scheduled_messages"]
                while listed["response_metadata"]["next_cursor"]:
                    listed = await call(
                        "chat.scheduledMessages.list",
                        limit=10,
                        oldest=NOW + 299,
                        latest=NOW + 599,
                        cursor=listed["response_metadata"]["next_cursor"],
                    )
                    found += listed["scheduled_messages"]
                assert len(found) == 31 and len({r["id"] for r in found}) == 31
                assert (await call("chat.scheduledMessages.list", channel="missing"))[
                    "error"
                ] == "invalid_channel"
                assert (await call("chat.scheduledMessages.list", oldest=3, latest=3))[
                    "error"
                ] == "invalid_arguments"
                assert (await call("chat.scheduledMessages.list", limit=True))[
                    "error"
                ] == "invalid_limit"
                assert (await call("chat.scheduledMessages.list", limit=1.5))[
                    "error"
                ] == "invalid_limit"
                assert (
                    await call(
                        "chat.deleteScheduledMessage",
                        channel=CHANNEL,
                        scheduled_message_id=outside["scheduled_message_id"],
                    )
                ) == {"ok": True}
                with Session(engine) as sync:
                    row = sync.exec(
                        select(ScheduledMessage).where(
                            ScheduledMessage.scheduled_message_id
                            == outside["scheduled_message_id"]
                        )
                    ).one()
                    assert (
                        row.status == "cancelled"
                        and row.text == ""
                        and row.revision == 1
                    )
        finally:
            engine.dispose()

    asyncio.run(run())


def test_failed_destination_and_rollback(world_url: str) -> None:
    async def run() -> None:
        app = create_app(world_url)
        async with app.router.lifespan_context(app):
            async with app.state.sessions() as session:
                user = await session.get(User, "U0000ANA")
                failed = await enqueue(
                    session,
                    user,
                    {"channel": CHANNEL, "post_at": NOW + 100, "text": "keep me"},
                    origin="ui",
                )
                sent = await enqueue(
                    session,
                    user,
                    {"channel": "C0000ENG", "post_at": NOW + 100, "text": "deliver me"},
                    origin="ui",
                )
                failed_id, sent_id = failed.id, sent.id
                channel = await session.get(Channel, CHANNEL)
                channel.is_archived = True
                await session.commit()
            async with app.state.sessions() as session:
                await advance_clock(session, 100, commit=False)
                assert (
                    await session.get(ScheduledMessage, failed_id)
                ).status == "failed"
                assert (await session.get(ScheduledMessage, sent_id)).status == "sent"
                await session.rollback()
            async with app.state.sessions() as session:
                assert (await session.get(WorldMeta, "clock_us")).value == str(CLOCK_US)
                assert (
                    await session.get(ScheduledMessage, failed_id)
                ).status == "pending"
                assert not (
                    await session.exec(
                        select(Message).where(Message.text == "deliver me")
                    )
                ).all()
                await advance_clock(session, 100)
            async with app.state.sessions() as session:
                failed = await session.get(ScheduledMessage, failed_id)
                assert (
                    failed.status == "failed"
                    and failed.error == "is_archived"
                    and failed.text == "keep me"
                )
                assert (await session.get(ScheduledMessage, sent_id)).status == "sent"

    asyncio.run(run())


def test_long_lived_session_refreshes_edited_job(world_url: str) -> None:
    async def run() -> None:
        app = create_app(world_url)
        async with app.router.lifespan_context(app):
            async with app.state.sessions() as original:
                user = await original.get(User, "U0000ANA")
                row = await enqueue(
                    original,
                    user,
                    {"channel": CHANNEL, "post_at": NOW + 100, "text": "old"},
                    origin="ui",
                    commit=True,
                )
                async with app.state.sessions() as other:
                    changed = await other.get(ScheduledMessage, row.id)
                    changed.text = "edited"
                    changed.post_at = NOW + 60
                    await other.commit()
                await advance_clock(original, 60)
                assert (
                    row.status == "sent" and row.text == "" and row.post_at == NOW + 60
                )
                messages = (
                    await original.exec(select(Message).where(Message.text == "edited"))
                ).all()
                assert len(messages) == 1 and messages[0].user_id == user.id
                assert not (
                    await original.exec(select(Message).where(Message.text == "old"))
                ).all()

    asyncio.run(run())


@pytest.mark.parametrize(
    "change,error",
    [
        ("archived", "is_archived"),
        ("membership", "not_in_channel"),
        ("deactivated", "account_inactive"),
    ],
)
def test_long_lived_session_refreshes_author_and_destination(
    world_url: str, change: str, error: str
) -> None:
    async def run() -> None:
        app = create_app(world_url)
        async with app.router.lifespan_context(app):
            async with app.state.sessions() as original:
                user = await original.get(User, "U0000ANA")
                row = await enqueue(
                    original,
                    user,
                    {"channel": CHANNEL, "post_at": NOW + 60, "text": "do not send"},
                    origin="ui",
                    commit=True,
                )
                channel = await original.get(Channel, CHANNEL)
                member = await original.get(Member, (CHANNEL, user.id))
                assert channel and member and not user.deleted
                await original.commit()
                async with app.state.sessions() as other:
                    if change == "archived":
                        (await other.get(Channel, CHANNEL)).is_archived = True
                    elif change == "membership":
                        await other.delete(await other.get(Member, (CHANNEL, user.id)))
                    else:
                        (await other.get(User, user.id)).deleted = True
                    await other.commit()
                await advance_clock(original, 60)
                assert (
                    row.status == "failed"
                    and row.error == error
                    and row.text == "do not send"
                )
                assert not (
                    await original.exec(
                        select(Message).where(Message.text == "do not send")
                    )
                ).all()

    asyncio.run(run())


def test_locked_cancel_refresh_and_channel_autoflush(world_url: str) -> None:
    async def run() -> None:
        app = create_app(world_url)
        async with app.router.lifespan_context(app):
            async with app.state.sessions() as original:
                user = await original.get(User, "U0000ANA")
                original.info["scheduling_token_fingerprint"] = "trusted"
                row = await enqueue(
                    original,
                    user,
                    {"channel": CHANNEL, "post_at": NOW + 120, "text": "keep"},
                    origin="api",
                    commit=True,
                )
                async with app.state.sessions() as other:
                    changed = await other.get(ScheduledMessage, row.id)
                    changed.post_at = NOW + 60
                    await other.commit()
                with pytest.raises(ApiError) as error:
                    await delete_scheduled(
                        original,
                        user,
                        {
                            "channel": CHANNEL,
                            "scheduled_message_id": row.scheduled_message_id,
                        },
                    )
                assert (
                    error.value.code == "invalid_scheduled_message_id"
                    and row.post_at == NOW + 60
                )
                await original.rollback()
                user = await original.get(User, "U0000ANA")
                channel = await original.get(Channel, CHANNEL)
                channel.topic = "pending edit"
                refreshed = await require_channel(
                    original, user, {"channel": CHANNEL}, "not_in_channel"
                )
                assert refreshed.topic == "pending edit"
                await original.rollback()

    asyncio.run(run())


def test_near_max_clock_and_zero_drain(world_url: str) -> None:
    async def run() -> None:
        app = create_app(world_url)
        async with app.router.lifespan_context(app):
            async with app.state.sessions() as session:
                clock = await session.get(WorldMeta, "clock_us")
                clock.value = str(2**63 - 1 - 2_000_000)
                user = await session.get(User, "U0000ANA")
                session.add(
                    ScheduledMessage(
                        id=str(uuid4()),
                        scheduled_message_id="QOVERFLOW",
                        user_id=user.id,
                        channel_id=CHANNEL,
                        text="future",
                        post_at=2**63 - 1,
                        date_created=NOW,
                        origin="ui",
                    )
                )
                await session.commit()
                await advance_clock(session, 0)
                assert clock.value == str(2**63 - 1 - 2_000_000)
                with pytest.raises(ApiError) as error:
                    await enqueue(
                        session,
                        user,
                        {
                            "channel": CHANNEL,
                            "post_at": (2**63 - 1) // 1_000_000 + 1,
                            "text": "too far",
                        },
                        origin="ui",
                    )
                assert error.value.code == "time_too_far"
                await session.rollback()

    asyncio.run(run())
