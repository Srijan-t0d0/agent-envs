"""Transaction prerequisite for sending a new-message draft."""

import asyncio
from typing import Any

import httpx
import pytest
from sqlalchemy import create_engine
from sqlmodel import Session, select
from sqlmodel.ext.asyncio.session import AsyncSession

from chatter import compose_drafts, group_names
from chatter.conversations import conversations_open
from chatter.messages import chat_post_message
from chatter.models import Channel, ComposeDraft, Draft, Member, Message, User
from chatter.ui import create_ui_app
from chatter.world import drop_world, fresh_world


def test_open_without_commit_rolls_back_new_conversation(world_url: str) -> None:
    async def run() -> None:
        app = create_ui_app(world_url)
        async with app.router.lifespan_context(app):
            async with app.state.sessions() as session:
                user = await session.get(User, "U0000ANA")
                assert user is not None
                result = await conversations_open(
                    session, user, {"users": "U0000BEN,U0000DIA"}, commit=False
                )
                channel_id = result["channel"]["id"]
                assert await session.get(Channel, channel_id) is not None
                members = (
                    await session.exec(
                        select(Member).where(Member.channel_id == channel_id)
                    )
                ).all()
                assert {member.user_id for member in members} == {
                    "U0000ANA",
                    "U0000BEN",
                    "U0000DIA",
                }
                await session.rollback()
            async with app.state.sessions() as session:
                assert await session.get(Channel, channel_id) is None
                assert not (
                    await session.exec(
                        select(Member).where(Member.channel_id == channel_id)
                    )
                ).all()

    asyncio.run(run())


def test_compose_lifecycle_send_and_rollback(
    world_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def run() -> None:
        app = create_ui_app(world_url)
        engine = create_engine(world_url)
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://test",
                headers={"Authorization": "Bearer xoxp-ana"},
            ) as client,
        ):
            payload: dict[str, Any] = {
                "id": "ce212071-10c1-44d2-90de-781917324b59",
                "users": [],
                "channel": "",
                "name": "",
                "expected_name": "",
                "text": "",
                "revision": 0,
                "deleted": False,
                "blocks": None,
                "scheduled_id": None,
                "scheduled_revision": None,
                "thread_ts": "",
                "message_link": None,
                "updated_us": 0,
            }
            assert (
                await client.get("/ui/compose-draft", params={"id": payload["id"]})
            ).json()["draft"] == payload
            assert (
                await client.get(
                    "/ui/compose-drafts", headers={"Authorization": "Bearer invalid"}
                )
            ).status_code == 401
            assert not (
                await client.post(
                    "/ui/compose-draft", json=payload | {"revision": True}
                )
            ).json()["ok"]
            assert not (
                await client.post(
                    "/ui/compose-draft",
                    json=payload | {"users": ["missing"], "text": "x"},
                )
            ).json()["ok"]
            with Session(engine) as session:
                before_channels = len(session.exec(select(Channel)).all())
                before_members = len(session.exec(select(Member)).all())
            payload.update(users=["U0000BEN", "U0000DIA"], text="exact message")
            result = (await client.post("/ui/compose-draft", json=payload)).json()
            assert result["ok"]
            payload = result["draft"]
            assert (await client.get("/ui/compose-drafts")).json()["drafts"] == [
                payload
            ]
            assert (
                await client.get(
                    "/ui/compose-drafts", headers={"Authorization": "Bearer xoxp-ben"}
                )
            ).json()["drafts"] == []
            assert (
                await client.post(
                    "/ui/draft",
                    json={"channel": "C0000GEN", "text": "ordinary", "revision": 0},
                )
            ).json()["ok"]
            with Session(engine) as session:
                assert len(session.exec(select(Channel)).all()) == before_channels
                assert len(session.exec(select(Member)).all()) == before_members
                assert session.exec(select(Draft)).all()
            switched = (
                await client.post(
                    "/ui/compose-draft", json=payload | {"users": ["U0000BEN"]}
                )
            ).json()["draft"]
            assert (await client.post("/ui/compose-draft", json=payload)).json()[
                "draft"
            ] == switched
            payload = (
                await client.post(
                    "/ui/compose-draft",
                    json=switched | {"users": ["U0000BEN", "U0000DIA"], "name": "Team"},
                )
            ).json()["draft"]
            original = chat_post_message

            async def fail(
                session: AsyncSession,
                user: User,
                args: dict[str, Any],
                **kwargs: Any,
            ) -> dict[str, Any]:
                await original(session, user, args, **kwargs)
                raise RuntimeError("after flush")

            monkeypatch.setattr(compose_drafts, "chat_post_message", fail)
            with pytest.raises(RuntimeError, match="after flush"):
                await client.post("/ui/compose-send", json=payload)
            monkeypatch.setattr(compose_drafts, "chat_post_message", original)
            original_update = group_names.update_group_name

            async def fail_after_name(
                session: AsyncSession, user: User, channel: Channel, name: str
            ) -> None:
                await original_update(session, user, channel, name)
                await session.flush()
                raise RuntimeError("after name flush")

            monkeypatch.setattr(compose_drafts, "update_group_name", fail_after_name)
            with pytest.raises(RuntimeError, match="after name flush"):
                await client.post("/ui/compose-send", json=payload)
            monkeypatch.setattr(compose_drafts, "update_group_name", original_update)
            with Session(engine) as session:
                assert len(session.exec(select(Channel)).all()) == before_channels
                assert len(session.exec(select(Member)).all()) == before_members
                assert not session.exec(
                    select(Message).where(Message.text == "exact message")
                ).all()
                row = session.get(ComposeDraft, ("U0000ANA", payload["id"]))
                assert (
                    row
                    and row.revision == payload["revision"]
                    and row.text == payload["text"]
                )
            results = [
                r.json()
                for r in await asyncio.gather(
                    client.post("/ui/compose-send", json=payload),
                    client.post("/ui/compose-send", json=payload),
                )
            ]
            success = next(r for r in results if r["ok"])
            conflict = next(r for r in results if not r["ok"])
            assert (
                conflict["error"] == "draft_conflict"
                and conflict["draft"] == success["draft"]
            )
            assert success["draft"]["deleted"] and success["draft"]["text"] == ""
            assert (
                await client.get("/ui/compose-draft", params={"id": payload["id"]})
            ).json()["draft"] == success["draft"]
            with Session(engine) as session:
                messages = session.exec(
                    select(Message).where(Message.channel_id == success["channel"])
                ).all()
                posted = [
                    message for message in messages if message.text == "exact message"
                ]
                events = [
                    message for message in messages if message.subtype == "group_name"
                ]
                assert len(posted) == len(events) == 1
                assert posted[0].ts < events[0].ts
            other = fresh_world()
            try:
                other_engine = create_engine(other)
                with Session(other_engine) as session:
                    assert not session.exec(select(ComposeDraft)).all()
                other_engine.dispose()
            finally:
                drop_world(other)
        engine.dispose()

    asyncio.run(run())


def test_compose_self_recipients(world_url: str) -> None:
    async def run() -> None:
        app = create_ui_app(world_url)
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://test",
                headers={"Authorization": "Bearer xoxp-ana"},
            ) as client,
        ):
            async with app.state.sessions() as session:
                user = await session.get(User, "U0000ANA")
                assert user is not None
                existing = await conversations_open(
                    session, user, {"users": "U0000BEN"}
                )
                dm_id = existing["channel"]["id"]
            normal = {"channel": dm_id, "text": "ordinary draft", "revision": 0}
            assert (await client.post("/ui/draft", json=normal)).json()["ok"]
            base: dict[str, Any] = {
                "id": "9c212071-10c1-44d2-90de-781917324b59",
                "users": ["U0000ANA"],
                "channel": "",
                "name": "",
                "expected_name": "",
                "text": " exact self text\n",
                "revision": 0,
                "deleted": False,
            }
            saved = (await client.post("/ui/compose-draft", json=base)).json()
            assert saved["ok"] and saved["draft"]["users"] == ["U0000ANA"]
            sent = (await client.post("/ui/compose-send", json=saved["draft"])).json()
            assert sent["ok"] and sent["message"]["text"] == base["text"]
            self_id = sent["channel"]
            mixed = base | {
                "id": "ac212071-10c1-44d2-90de-781917324b59",
                "users": ["U0000ANA", "U0000BEN"],
                "text": "mixed recipients",
            }
            saved_mixed = (await client.post("/ui/compose-draft", json=mixed)).json()
            assert saved_mixed["ok"]
            sent_mixed = (
                await client.post("/ui/compose-send", json=saved_mixed["draft"])
            ).json()
            assert sent_mixed["ok"] and sent_mixed["channel"] == dm_id
            assert (await client.get("/ui/draft", params={"channel": dm_id})).json()[
                "draft"
            ]["text"] == normal["text"]
            async with app.state.sessions() as session:
                for channel_id, expected in (
                    (self_id, {"U0000ANA"}),
                    (dm_id, {"U0000ANA", "U0000BEN"}),
                ):
                    members = (
                        await session.exec(
                            select(Member).where(Member.channel_id == channel_id)
                        )
                    ).all()
                    assert len(members) == len(expected)
                    assert {member.user_id for member in members} == expected
                messages = (
                    await session.exec(
                        select(Message).where(Message.text == base["text"])
                    )
                ).all()
                assert len(messages) == 1 and messages[0].channel_id == self_id

    asyncio.run(run())


def test_compose_unavailable_and_name_race(world_url: str) -> None:
    async def run() -> None:
        app = create_ui_app(world_url)
        engine = create_engine(world_url)
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://test",
                headers={"Authorization": "Bearer xoxp-ana"},
            ) as client,
        ):
            payload: dict[str, Any] = {
                "id": "fa212071-10c1-44d2-90de-781917324b59",
                "users": ["U0000BEN", "U0000DIA"],
                "channel": "",
                "name": "Proposed",
                "expected_name": "",
                "text": "keep me",
                "revision": 0,
                "deleted": False,
            }
            payload = (await client.post("/ui/compose-draft", json=payload)).json()[
                "draft"
            ]
            async with app.state.sessions() as session:
                user = await session.get(User, "U0000ANA")
                assert user
                opened = await conversations_open(
                    session, user, {"users": "U0000BEN,U0000DIA"}
                )
                channel_id = opened["channel"]["id"]
            with Session(engine) as session:
                channel = session.get(Channel, channel_id)
                assert channel
                channel.group_display_name = "Someone else"
                session.add(channel)
                session.commit()
            result = (await client.post("/ui/compose-send", json=payload)).json()
            assert result["error"] == "name_changed"
            with Session(engine) as session:
                channel = session.get(Channel, channel_id)
                assert channel and channel.group_display_name == "Someone else"
                assert not session.exec(
                    select(Message).where(Message.text == "keep me")
                ).all()
                recipient = session.get(User, "U0000BEN")
                assert recipient
                recipient.deleted = True
                session.add(recipient)
                session.commit()
            assert (
                await client.post(
                    "/ui/compose-draft", json=payload | {"text": "changed"}
                )
            ).json()["error"] == "user_disabled"
            assert (
                await client.get("/ui/compose-draft", params={"id": payload["id"]})
            ).json()["draft"] == payload
            cleared = (
                await client.post(
                    "/ui/compose-draft", json=payload | {"text": "", "deleted": True}
                )
            ).json()["draft"]
            assert cleared["deleted"] and cleared["revision"] == payload["revision"] + 1
            assert (await client.post("/ui/compose-draft", json=payload)).json()[
                "draft"
            ] == cleared
            assert (await client.get("/ui/compose-drafts")).json()["drafts"] == []
        engine.dispose()

    asyncio.run(run())
