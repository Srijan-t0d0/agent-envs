"""Sent service contracts; the parent runner supplies disposable worlds."""

import asyncio
import base64
import json
from typing import Any

import httpx
import pytest
from sqlalchemy import event
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from chatter import seed
from chatter.conversations import message_objects
from chatter.models import (
    Channel,
    ForwardSnapshot,
    Member,
    Message,
    MessageLink,
    User,
)
from chatter.sent_ui import list_sent
from chatter.ui import create_ui_app
from chatter.wire import ApiError, make_ts

ANA = "U0000ANA"
BEN = "U0000BEN"


@pytest.mark.parametrize("add_reply", [False, True])
def test_root_projection_can_cross_reply_change(
    world_url: str, monkeypatch: pytest.MonkeyPatch, add_reply: bool
) -> None:
    from chatter import sent_ui

    async def run() -> None:
        app = create_ui_app(world_url)
        async with app.router.lifespan_context(app):
            async with app.state.sessions() as session:
                session.add(
                    Channel(id="CSENTRACE", name="sent-race", created=1, creator=ANA)
                )
                await session.flush()
                session.add(Member(channel_id="CSENTRACE", user_id=ANA))
                session.add(
                    Message(channel_id="CSENTRACE", ts=20, user_id=ANA, text="root")
                )
                await session.flush()
                session.add(
                    Message(
                        channel_id="CSENTRACE",
                        ts=21,
                        user_id=BEN,
                        text="reply",
                        thread_ts=20,
                        deleted=add_reply,
                    )
                )
                await session.commit()

            async def project_after_reply_change(
                session: AsyncSession,
                channel: str,
                messages: list[Message],
                **kwargs: Any,
            ) -> list[dict[str, Any]]:
                if channel == "CSENTRACE":
                    async with app.state.sessions() as other:
                        reply = await other.get(Message, (channel, 21))
                        reply.deleted = not add_reply
                        other.add(reply)
                        await other.commit()
                return await message_objects(session, channel, messages, **kwargs)

            monkeypatch.setattr(sent_ui, "message_objects", project_after_reply_change)
            async with app.state.sessions() as session:
                rows = (await list_sent(session, ANA))["messages"]
                row = next(row for row in rows if row["channel_id"] == "CSENTRACE")
                root_ts = make_ts(20, None)
                assert row["thread_ts"] == (None if add_reply else root_ts)
                assert row["message"].get("thread_ts") == (
                    root_ts if add_reply else None
                )

    asyncio.run(run())


def test_contexts_transitions_and_membership(world_url: str) -> None:
    async def run() -> None:
        app = create_ui_app(world_url)
        async with app.router.lifespan_context(app):
            async with app.state.sessions() as session:
                for ident, archived, private in (
                    ("CSENT1", False, False),
                    ("CSENT2", True, False),
                    ("CSENTSECRET", False, True),
                    ("CSENTPUBLIC", False, False),
                ):
                    session.add(
                        Channel(
                            id=ident,
                            name=ident,
                            created=1,
                            creator=ANA,
                            is_archived=archived,
                            is_private=private,
                        )
                    )
                await session.flush()
                session.add_all(
                    [
                        Member(channel_id="CSENT1", user_id=ANA),
                        Member(channel_id="CSENT2", user_id=ANA),
                    ]
                )

                def msg(channel: str, ts: int, user: str = ANA, **kw: Any) -> Message:
                    return Message(
                        channel_id=channel, ts=ts, user_id=user, text=f"m{ts}", **kw
                    )

                roots = [
                    msg("CSENT1", 10),
                    msg("CSENT1", 20),
                    msg("CSENT1", 30),
                    msg("CSENT1", 40, user=BEN, deleted=True),
                    msg("CSENT2", 50),
                    msg("CSENT2", 60),
                    msg("CSENTSECRET", 80),
                    msg("CSENTPUBLIC", 90),
                    msg("CSENT1", 100, subtype="channel_archive"),
                    msg("CSENT1", 110, deleted=True),
                    msg("CSENT1", 120, user=BEN),
                ]
                session.add_all(roots)
                await session.flush()
                children = [
                    msg("CSENT1", 31, thread_ts=30),
                    msg("CSENT1", 41, thread_ts=40),
                    msg("CSENT2", 61, user=BEN, thread_ts=60),
                ]
                session.add_all(children)
                await session.flush()
                # The FK permits a reply-to-reply; it must not be treated as a valid root.
                session.add(msg("CSENT1", 130, thread_ts=31))
                await session.commit()

            async with app.state.sessions() as session:
                # Every own message is its own row (not one head per context).
                async def sent() -> list[tuple[str, str | None, str]]:
                    result = await list_sent(session, ANA)
                    return [
                        (r["channel_id"], r["thread_ts"], r["message"]["text"])
                        for r in result["messages"]
                        if r["channel_id"].startswith("CSENT")
                    ]

                def ts(n: int) -> str:
                    return make_ts(n, None)

                initial = await sent()
                assert initial == [
                    ("CSENT2", ts(60), "m60"),
                    ("CSENT2", None, "m50"),
                    ("CSENT1", ts(40), "m41"),
                    ("CSENT1", ts(30), "m31"),
                    ("CSENT1", ts(30), "m30"),
                    ("CSENT1", None, "m20"),
                    ("CSENT1", None, "m10"),
                ]
                projected = {
                    r["message"]["text"]: r["message"]
                    for r in (await list_sent(session, ANA))["messages"]
                }
                assert "thread_ts" not in projected["m20"]
                assert projected["m60"]["thread_ts"] == ts(60)
                assert projected["m30"]["thread_ts"] == ts(30)
                session.add(
                    Message(
                        channel_id="CSENT1",
                        ts=21,
                        user_id=BEN,
                        text="cross-author reply",
                        thread_ts=20,
                    )
                )
                await session.commit()
                assert ("CSENT1", ts(20), "m20") in await sent()
                reply = await session.get(Message, ("CSENT1", 21))
                reply.deleted = True
                session.add(reply)
                await session.commit()
                assert ("CSENT1", None, "m20") in await sent()
                root = await session.get(Message, ("CSENT1", 20))
                root.deleted = True
                session.add(root)
                await session.commit()
                assert all(text != "m20" for _, _, text in await sent())
                assert all(
                    "CSENTSECRET" not in str(row) and "CSENTPUBLIC" not in str(row)
                    for row in (await list_sent(session, ANA))["messages"]
                )

    asyncio.run(run())


def test_keyset_ties_validation_and_no_writes(world_url: str) -> None:
    async def run() -> None:
        app = create_ui_app(world_url)
        async with app.router.lifespan_context(app):
            async with app.state.sessions() as session:
                for channel in ("CSENTA", "CSENTB", "CSENTC"):
                    session.add(
                        Channel(id=channel, name=channel, created=1, creator=ANA)
                    )
                await session.flush()
                for channel in ("CSENTA", "CSENTB", "CSENTC"):
                    session.add(Member(channel_id=channel, user_id=ANA))
                    session.add(
                        Message(
                            channel_id=channel,
                            ts=9_000_000_000_000_000,
                            user_id=ANA,
                            text=channel,
                        )
                    )
                await session.commit()
            async with app.state.sessions() as session:
                first = await list_sent(session, ANA, limit=2)
                assert [r["channel_id"] for r in first["messages"]] == [
                    "CSENTC",
                    "CSENTB",
                ]
                second = await list_sent(
                    session, ANA, limit=2, cursor=first["next_cursor"]
                )
                assert second["messages"][0]["channel_id"] == "CSENTA"
                seen = first["messages"] + second["messages"]
                cursor = second["next_cursor"]
                while cursor:
                    page = await list_sent(session, ANA, limit=2, cursor=cursor)
                    seen.extend(page["messages"])
                    cursor = page["next_cursor"]
                assert seen == (await list_sent(session, ANA, limit=999))["messages"]
                # A cursor is only a boundary, never an access grant.
                assert not any(
                    r["channel_id"].startswith("CSENT")
                    for r in (
                        await list_sent(session, BEN, cursor=first["next_cursor"])
                    )["messages"]
                )
                statements = []

                def record(
                    conn: Any,
                    cursor: Any,
                    statement: str,
                    parameters: Any,
                    context: Any,
                    executemany: bool,
                ) -> None:
                    statements.append(statement)

                event.listen(session.bind.sync_engine, "before_cursor_execute", record)
                try:
                    bad: list[Any] = [
                        "%",
                        "e30=",
                        base64.urlsafe_b64encode(
                            json.dumps(["sent", 2**63, "C", -1]).encode()
                        ).decode(),
                        7,
                    ]
                    for value in bad:
                        with pytest.raises(ApiError, match="invalid_cursor"):
                            await list_sent(session, ANA, cursor=value)
                    limits: list[Any] = [0, -1, 1000, True, "1", None]
                    for limit in limits:
                        with pytest.raises(ApiError, match="invalid_limit"):
                            await list_sent(session, ANA, limit=limit)
                    assert statements == []
                finally:
                    event.remove(
                        session.bind.sync_engine, "before_cursor_execute", record
                    )

    asyncio.run(run())


def test_sent_route_auth_paging_metadata_and_read_only(world_url: str) -> None:
    async def run() -> None:
        app = create_ui_app(world_url)
        async with app.router.lifespan_context(app):
            async with app.state.sessions() as session:
                session.add_all(
                    [
                        Channel(
                            id="CSENTPRIVATE",
                            name="secret",
                            created=1,
                            creator=ANA,
                            is_private=True,
                        ),
                        Channel(
                            id="CSENTSHARED", name="shared", created=1, creator=ANA
                        ),
                    ]
                )
                await session.flush()
                session.add_all(
                    [
                        Member(channel_id="CSENTPRIVATE", user_id=ANA),
                        Member(channel_id="CSENTSHARED", user_id=ANA),
                        Member(channel_id="CSENTSHARED", user_id=BEN),
                        Message(
                            channel_id="CSENTPRIVATE",
                            ts=9_000_000_000_000_000,
                            user_id=ANA,
                            text="private body",
                        ),
                        Message(
                            channel_id="CSENTSHARED",
                            ts=8_000_000_000_000_000,
                            user_id=BEN,
                            text="ben body",
                        ),
                    ]
                )
                await session.commit()
                engine = session.bind.sync_engine

            writes = []

            def record(
                conn: Any,
                cursor: Any,
                statement: str,
                parameters: Any,
                context: Any,
                executemany: bool,
            ) -> None:
                if statement.lstrip().split(None, 1)[0].upper() in {
                    "INSERT",
                    "UPDATE",
                    "DELETE",
                }:
                    writes.append(statement)

            event.listen(engine, "before_cursor_execute", record)
            try:
                async with httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=app), base_url="http://test"
                ) as client:
                    assert (await client.get("/ui/sent")).status_code == 401
                    assert (
                        await client.get(
                            "/ui/sent", headers={"Authorization": "Bearer invalid"}
                        )
                    ).status_code == 401
                    ana = {"Authorization": "Bearer xoxp-ana"}
                    ben = {"Authorization": "Bearer xoxp-ben"}
                    sent = (
                        await client.get("/ui/sent", headers=ana, params={"limit": "1"})
                    ).json()
                    scheduled = (await client.get("/ui/scheduled", headers=ana)).json()
                    assert set(sent) == {
                        "ok",
                        "messages",
                        "next_cursor",
                        "world_time",
                        "timezone",
                    }
                    assert (
                        sent["ok"]
                        and sent["messages"][0]["channel_id"] == "CSENTPRIVATE"
                    )
                    assert sent["messages"][0]["message"]["text"] == "private body"
                    assert sent["next_cursor"]
                    assert sent["world_time"] == scheduled["world_time"]
                    assert sent["timezone"] == scheduled["timezone"]
                    assert set(sent["timezone"]) == {"name", "label", "offset"}
                    next_page = (
                        await client.get(
                            "/ui/sent",
                            headers=ana,
                            params={"cursor": sent["next_cursor"], "limit": "1"},
                        )
                    ).json()
                    assert next_page["ok"] and all(
                        row["channel_id"] != "CSENTPRIVATE"
                        for row in next_page["messages"]
                    )
                    other = (
                        await client.get(
                            "/ui/sent", headers=ben, params={"user_id": ANA}
                        )
                    ).json()
                    assert other["ok"] and all(
                        row["message"]["user"] == BEN for row in other["messages"]
                    )
                    assert "CSENTPRIVATE" not in json.dumps(
                        other
                    ) and "private body" not in json.dumps(other)
                    assert any(
                        row["channel_id"] == "CSENTSHARED" for row in other["messages"]
                    )
                    for params, error in (
                        ({"cursor": "%"}, "invalid_cursor"),
                        ({"limit": "true"}, "invalid_limit"),
                        ({"limit": "0"}, "invalid_limit"),
                        ({"limit": "1000"}, "invalid_limit"),
                        ({"limit": "1.5"}, "invalid_limit"),
                    ):
                        result = (
                            await client.get("/ui/sent", headers=ana, params=params)
                        ).json()
                        assert result == {"ok": False, "error": error}
                    assert writes == []
            finally:
                event.remove(engine, "before_cursor_execute", record)

    asyncio.run(run())


def test_seed_14_audit_read_only(world_url: str) -> None:
    async def run() -> None:
        app = create_ui_app(world_url)
        async with app.router.lifespan_context(app), app.state.sessions() as session:
            before = list((await session.exec(select(Message))).all())
            assert len(before) == len(seed.MESSAGES)
            before_values = [row.model_dump() for row in before]
            await list_sent(session, ANA)
            after = list(
                (
                    await session.exec(
                        select(Message).execution_options(populate_existing=True)
                    )
                ).all()
            )
            assert len(after) == len(seed.MESSAGES)
            assert sorted(
                before_values, key=lambda row: (row["channel_id"], row["ts"])
            ) == sorted(
                [row.model_dump() for row in after],
                key=lambda row: (row["channel_id"], row["ts"]),
            )

    asyncio.run(run())


def test_projection_uses_viewer_and_frozen_payload(world_url: str) -> None:
    async def run() -> None:
        app = create_ui_app(world_url)
        async with app.router.lifespan_context(app):
            async with app.state.sessions() as session:
                session.add_all(
                    [
                        Channel(id="CSENTDEST", name="dest", created=1, creator=ANA),
                        Channel(id="CSENTQUOTE", name="quote", created=1, creator=ANA),
                        Channel(
                            id="CSENTSRC",
                            name="source secret",
                            created=1,
                            creator=BEN,
                            is_private=True,
                        ),
                    ]
                )
                await session.flush()
                session.add_all(
                    [
                        Member(channel_id="CSENTDEST", user_id=ANA),
                        Member(channel_id="CSENTQUOTE", user_id=ANA),
                    ]
                )
                snapshot: ForwardSnapshot = {
                    "channel": "CSENTSRC",
                    "ts": "0.000001",
                    "thread_ts": None,
                    "user": BEN,
                    "author_name": "Ben",
                    "text": "shared frozen quote",
                    "blocks": None,
                    "kind": "channel",
                    "label": "source secret",
                    "permalink": "https://chatter.test/archives/CSENTSRC/p0000001",
                    "is_private": True,
                }
                link: MessageLink = {
                    "source_channel": "CSENTSRC",
                    "source_ts": "0.000001",
                    "source_thread_ts": None,
                    "permalink": snapshot["permalink"],
                    "label": "source secret",
                    "preview": snapshot,
                    "preview_enabled": True,
                }
                session.add(
                    Message(
                        channel_id="CSENTDEST",
                        ts=9_000_000_000_000_000,
                        user_id=ANA,
                        text="comment",
                        forward_snapshot=snapshot,
                        message_link=link,
                    )
                )
                session.add(
                    Message(
                        channel_id="CSENTQUOTE",
                        ts=8_000_000_000_000_000,
                        user_id=ANA,
                        text="",
                        forward_snapshot=snapshot,
                    )
                )
                await session.commit()
            async with app.state.sessions() as session:
                items = (await list_sent(session, ANA))["messages"]
                item = next(
                    value for value in items if value["channel_id"] == "CSENTDEST"
                )
                quote = next(
                    value for value in items if value["channel_id"] == "CSENTQUOTE"
                )
                assert quote["message"]["text"] == ""
                assert (
                    quote["message"]["forward_snapshot"]["text"]
                    == "shared frozen quote"
                )
                row = await session.get(Message, ("CSENTDEST", 9_000_000_000_000_000))
                viewer = await session.get(User, ANA)
                expected = (
                    await message_objects(
                        session, "CSENTDEST", [row], display=True, viewer=viewer
                    )
                )[0]
                assert item["message"] == expected
                assert expected["text"] == "comment"
                assert expected["forward_snapshot"]["text"] == "shared frozen quote"
                assert expected["forward_snapshot"]["label"] == "Private channel"
                assert expected["message_link"]["label"] == "Private message"
                assert expected["message_link"]["preview"]["label"] == "Private channel"

    asyncio.run(run())
