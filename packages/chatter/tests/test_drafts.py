"""Private drafts persist independently of messages and other users."""

import asyncio
import json
from typing import Any

import httpx
import pytest
from sqlalchemy import create_engine
from sqlmodel import Session, select
from sqlmodel.ext.asyncio.session import AsyncSession

from chatter import drafts
from chatter.conversations import chat_post_message
from chatter.models import Channel, Draft, Member, Message, User
from chatter.ui import create_ui_app
from chatter.world import drop_world, fresh_world

ANA = {"Authorization": "Bearer xoxp-ana"}
BEN = {"Authorization": "Bearer xoxp-ben"}
CHANNEL = "C0000GEN"
ROOT = "1793444400.000200"


def test_draft_lifecycle_and_races(world_url: str) -> None:
    async def run() -> None:
        app = create_ui_app(world_url)
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://test",
                headers=ANA,
            ) as client,
        ):

            async def save(text: str, revision: int, **extra: str) -> dict[str, Any]:
                result: dict[str, Any] = (
                    await client.post(
                        "/ui/draft",
                        json={
                            "channel": CHANNEL,
                            "text": text,
                            "revision": revision,
                            **extra,
                        },
                    )
                ).json()
                return result

            empty = {
                "channel": CHANNEL,
                "thread_ts": "",
                "text": "",
                "blocks": None,
                "revision": 0,
                "updated_us": 0,
            }
            assert (
                await client.get("/ui/draft", params={"channel": CHANNEL})
            ).json() == {"ok": True, "draft": empty}
            first, second = await asyncio.gather(
                save("  first\n", 0), save("second", 0)
            )
            assert sorted([first["ok"], second["ok"]]) == [False, True]
            winner = first if first["ok"] else second
            loser = second if first["ok"] else first
            assert loser == {
                "ok": False,
                "error": "draft_conflict",
                "draft": winner["draft"],
            }
            assert winner["draft"]["revision"] == 1
            assert (await client.get("/ui/drafts")).json() == {
                "ok": True,
                "drafts": [winner["draft"]],
            }
            assert (await client.get("/ui/drafts", headers=BEN)).json() == {
                "ok": True,
                "drafts": [],
            }
            thread = await save(" thread ", 0, thread_ts="01793444400.000200")
            assert thread["draft"] == {
                "channel": CHANNEL,
                "thread_ts": ROOT,
                "text": " thread ",
                "blocks": None,
                "revision": 1,
                "updated_us": thread["draft"]["updated_us"],
            }
            assert thread["draft"]["updated_us"] > winner["draft"]["updated_us"]
            cleared = await save("", 1)
            assert cleared["draft"] == {
                **empty,
                "revision": 2,
                "updated_us": cleared["draft"]["updated_us"],
            }
            assert cleared["draft"]["updated_us"] > thread["draft"]["updated_us"]
            assert (await save("stale", 1))["error"] == "draft_conflict"
            assert (await client.get("/ui/drafts")).json()["drafts"] == [
                thread["draft"]
            ]
            assert (await save("again", 2))["draft"]["revision"] == 3
            other = fresh_world()
            try:
                other_engine = create_engine(other)
                with Session(other_engine) as session:
                    assert session.exec(select(Draft)).all() == []
                other_engine.dispose()
            finally:
                drop_world(other)
        reload_app = create_ui_app(world_url)
        async with (
            reload_app.router.lifespan_context(reload_app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=reload_app),
                base_url="http://test",
                headers=ANA,
            ) as reloaded,
        ):
            assert (
                await reloaded.get("/ui/draft", params={"channel": CHANNEL})
            ).json()["draft"]["text"] == "again"
            assert len((await reloaded.get("/ui/drafts")).json()["drafts"]) == 2

    asyncio.run(run())


def test_dm_and_deleted_thread_root(world_url: str) -> None:
    engine = create_engine(world_url)
    with Session(engine) as session:
        session.add(
            Channel(id="DTEST", name="", created=1, creator="U0000ANA", kind="im")
        )
        session.flush()
        session.add_all(
            [
                Member(channel_id="DTEST", user_id="U0000ANA"),
                Member(channel_id="DTEST", user_id="U0000BEN"),
            ]
        )
        root = session.get(Message, (CHANNEL, 1793444400000200))
        assert root
        root.deleted = True
        session.add(root)
        session.commit()
    engine.dispose()

    async def run() -> None:
        app = create_ui_app(world_url)
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://test",
                headers=ANA,
            ) as client,
        ):
            for channel, thread in [("DTEST", ""), (CHANNEL, ROOT)]:
                response = await client.post(
                    "/ui/draft",
                    json={
                        "channel": channel,
                        "thread_ts": thread,
                        "text": "saved",
                        "revision": 0,
                    },
                )
                assert response.json()["ok"] is True
            assert len((await client.get("/ui/drafts")).json()["drafts"]) == 2
            assert (
                await client.get("/ui/draft", params={"channel": "DTEST"}, headers=BEN)
            ).json()["draft"]["revision"] == 0

    asyncio.run(run())


def test_send_atomic_concurrent_and_reply(
    world_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine = create_engine(world_url)

    async def run() -> None:
        app = create_ui_app(world_url)
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://test",
                headers=ANA,
            ) as client,
        ):
            payload = {"channel": CHANNEL, "text": "exact message", "revision": 0}
            assert (await client.post("/ui/draft", json=payload)).json()["ok"]
            payload["revision"] = 1
            original = chat_post_message

            async def fail_after_flush(
                session: AsyncSession,
                user: User,
                args: dict[str, Any],
                **kwargs: Any,
            ) -> dict[str, Any]:
                await original(session, user, args, **kwargs)
                raise RuntimeError("injected after flush")

            monkeypatch.setattr(drafts, "chat_post_message", fail_after_flush)
            with pytest.raises(RuntimeError, match="injected"):
                await client.post("/ui/draft-send", json=payload)
            monkeypatch.setattr(drafts, "chat_post_message", original)
            with Session(engine) as session:
                assert not session.exec(
                    select(Message).where(Message.text == "exact message")
                ).all()
                draft = session.get(Draft, ("U0000ANA", CHANNEL, ""))
                assert draft and draft.text == "exact message" and draft.revision == 1
            for invalid in (
                {"text": ""},
                {"text": "changed"},
                {"revision": -1},
                {"text": "\0"},
            ):
                assert not (
                    await client.post("/ui/draft-send", json=payload | invalid)
                ).json()["ok"]
            mismatch = (
                await client.post("/ui/draft-send", json=payload | {"text": "changed"})
            ).json()
            assert (
                mismatch["error"] == "draft_conflict"
                and mismatch["draft"]["text"] == "exact message"
            )
            with Session(engine) as session:
                assert not session.exec(
                    select(Message).where(Message.text == "exact message")
                ).all()
                draft = session.get(Draft, ("U0000ANA", CHANNEL, ""))
                assert draft and draft.text == "exact message" and draft.revision == 1
            results = [
                r.json()
                for r in await asyncio.gather(
                    client.post("/ui/draft-send", json=payload),
                    client.post("/ui/draft-send", json=payload),
                )
            ]
            success = next(r for r in results if r["ok"])
            conflict = next(r for r in results if not r["ok"])
            assert conflict == {
                "ok": False,
                "error": "draft_conflict",
                "draft": success["draft"],
            }
            assert success["draft"]["text"] == "" and success["draft"]["revision"] == 2
            assert success["message"]["text"] == "exact message"
            assert (await client.get("/ui/draft", params={"channel": CHANNEL})).json()[
                "draft"
            ] == success["draft"]
            reply = {
                "channel": CHANNEL,
                "thread_ts": ROOT,
                "text": "reply text",
                "revision": 0,
            }
            assert (await client.post("/ui/draft", json=reply)).json()["ok"]
            reply["revision"] = 1
            result = (await client.post("/ui/draft-send", json=reply)).json()
            assert result["ok"] and result["message"]["thread_ts"] == ROOT
            assert result["draft"]["revision"] == 2 and result["draft"]["text"] == ""
            with Session(engine) as session:
                assert (
                    len(
                        session.exec(
                            select(Message).where(Message.text == "exact message")
                        ).all()
                    )
                    == 1
                )
                assert (
                    len(
                        session.exec(
                            select(Message).where(Message.text == "reply text")
                        ).all()
                    )
                    == 1
                )

    asyncio.run(run())
    engine.dispose()


def test_deleted_root_draft_recovery(world_url: str) -> None:
    engine = create_engine(world_url)

    async def run() -> None:
        app = create_ui_app(world_url)
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://test",
                headers=ANA,
            ) as client,
        ):
            channel, thread = "C0000LDS", "1793443200.000100"
            payload = {
                "channel": channel,
                "thread_ts": thread,
                "text": "recover me",
                "revision": 0,
            }
            assert (await client.post("/ui/draft", json=payload)).json()["ok"]
            with Session(engine) as session:
                root = session.get(Message, (channel, 1793443200000100))
                assert root
                root.deleted = True
                session.add(root)
                session.commit()
                before = [
                    (m.channel_id, m.ts, m.text, m.deleted)
                    for m in session.exec(select(Message)).all()
                ]
            payload["revision"] = 1
            assert (await client.get("/ui/drafts")).json()["drafts"][0][
                "text"
            ] == "recover me"
            assert (
                await client.get(
                    "/ui/draft", params={"channel": channel, "thread_ts": thread}
                )
            ).json()["draft"]["text"] == "recover me"
            assert (
                await client.get(
                    "/ui/draft",
                    params={"channel": channel, "thread_ts": thread},
                    headers=BEN,
                )
            ).json()["error"] == "channel_not_found"
            assert (
                await client.post("/ui/draft", headers=BEN, json=payload | {"text": ""})
            ).json()["error"] == "channel_not_found"
            assert (await client.post("/ui/draft", json=payload)).json()[
                "error"
            ] == "thread_not_found"
            assert (await client.post("/ui/draft-send", json=payload)).json()[
                "error"
            ] == "thread_not_found"
            cleared = (
                await client.post("/ui/draft", json=payload | {"text": ""})
            ).json()
            assert cleared["ok"] and cleared["draft"]["revision"] == 2
            assert (await client.get("/ui/drafts")).json()["drafts"] == []
            with Session(engine) as session:
                assert [
                    (m.channel_id, m.ts, m.text, m.deleted)
                    for m in session.exec(select(Message)).all()
                ] == before

    asyncio.run(run())
    engine.dispose()


def test_validation_auth_and_isolation(world_url: str) -> None:
    engine = create_engine(world_url)
    with Session(engine) as session:
        before = [
            (m.channel_id, m.ts, m.text) for m in session.exec(select(Message)).all()
        ]

    async def run() -> None:
        app = create_ui_app(world_url)
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://test",
                headers=ANA,
            ) as client,
        ):
            base = {"channel": CHANNEL, "text": "text", "revision": 0}
            for invalid in (
                {"text": "\0"},
                {"text": "\ud800"},
                {"text": "a" * 40001},
                {"text": 1},
                {"revision": -1},
                {"revision": True},
                {"revision": "0"},
                {"thread_ts": "bad"},
                {"thread_ts": "1793444460.000300"},
                {"thread_ts": "1793445000.000200"},
            ):
                result = await client.post(
                    "/ui/draft",
                    content=json.dumps(base | invalid),
                    headers={"Content-Type": "application/json"},
                )
                assert result.json()["ok"] is False
            for channel, error in [
                ("C0000LDS", "channel_not_found"),
                ("C0000OLD", "is_archived"),
            ]:
                headers = BEN if channel == "C0000LDS" else ANA
                assert (
                    await client.post(
                        "/ui/draft", headers=headers, json=base | {"channel": channel}
                    )
                ).json()["error"] == error
            assert (
                await client.get("/ui/drafts", headers={"Authorization": "Bearer bad"})
            ).status_code == 401
            with Session(engine) as session:
                user = session.get(User, "U0000ANA")
                assert user
                user.deleted = True
                session.add(user)
                session.commit()
            for path in ("/ui/drafts", "/ui/draft?channel=C0000GEN"):
                assert (await client.get(path)).status_code == 401
            assert (await client.post("/ui/draft", json=base)).status_code == 401
            assert (await client.post("/ui/draft-send", json=base)).status_code == 401

    asyncio.run(run())
    with Session(engine) as session:
        assert [
            (m.channel_id, m.ts, m.text) for m in session.exec(select(Message)).all()
        ] == before
        assert session.exec(select(Draft)).all() == []
    engine.dispose()
