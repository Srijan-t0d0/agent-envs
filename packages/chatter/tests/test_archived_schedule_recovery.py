"""Archived scheduled messages remain recoverable without their destination."""

import asyncio
from typing import Any
from uuid import uuid4

import httpx
import pytest
from chatter_client import json_reply
from sqlmodel import select

from chatter.models import Channel, ComposeDraft, Message, ScheduledMessage
from chatter.scheduling import advance_clock
from chatter.ui import create_ui_app

CHANNEL = "C0000GEN"
BLOCKS = [
    {
        "type": "rich_text",
        "elements": [
            {
                "type": "rich_text_section",
                "elements": [{"type": "text", "text": "rich body"}],
            }
        ],
    }
]


def test_archived_schedule_recovery(world_url: str) -> None:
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

            async def post(
                path: str, body: dict[str, Any], token: str = "xoxp-ana"
            ) -> dict[str, Any]:
                return json_reply(
                    await client.post(
                        "/ui/" + path,
                        json=body,
                        headers={"Authorization": "Bearer " + token},
                    )
                )

            async def listing(token: str = "xoxp-ana") -> list[dict[str, Any]]:
                messages: list[dict[str, Any]] = json_reply(
                    await client.get(
                        "/ui/scheduled", headers={"Authorization": "Bearer " + token}
                    )
                )["messages"]
                return messages

            ident, delete_id, control = (str(uuid4()) for _ in range(3))

            def body(ident: str, value: str) -> dict[str, Any]:
                return {
                    "id": ident,
                    "users": [],
                    "channel": CHANNEL,
                    "name": "",
                    "expected_name": "",
                    "text": value,
                    "blocks": BLOCKS,
                    "revision": 0,
                    "deleted": False,
                }

            for draft_id in (ident, delete_id, control):
                assert (await post("compose-draft", body(draft_id, "readable")))["ok"]
            rows = []
            for draft_id in (ident, delete_id):
                result = await post(
                    "compose-draft-schedule",
                    {
                        "id": draft_id,
                        "revision": 1,
                        "date": "2026-10-31",
                        "time": "12:05",
                    },
                )
                assert result["ok"]
                rows.append(result["scheduled"])
            assert all(r["destination_available"] is True for r in await listing())
            async with app.state.sessions() as session:
                channel = await session.get(Channel, CHANNEL)
                channel.is_archived = True
                await session.commit()
            before = await listing()
            assert {r["id"] for r in before} == {ident, delete_id}
            assert all(r["destination_available"] is False for r in before)
            pending = next(r for r in before if r["id"] == ident)
            rejected = await post(
                "scheduled-reschedule",
                {
                    "id": ident,
                    "revision": pending["revision"],
                    "date": "2026-10-31",
                    "time": "12:15",
                },
            )
            assert rejected["error"] == "is_archived"
            assert await listing() == before
            assert await listing("xoxp-ben") == []
            async with app.state.sessions() as session:
                count = len((await session.exec(select(Message))).all())
                channel_count = len((await session.exec(select(Channel))).all())
                await advance_clock(session, 365)
            async with app.state.sessions() as session:
                assert len((await session.exec(select(Message))).all()) == count
                for original in rows:
                    queued = await session.get(ScheduledMessage, original["id"])
                    assert (
                        queued.status == "failed"
                        and queued.error == "is_archived"
                        and queued.channel_id == CHANNEL
                    )
                    assert (
                        queued.text == original["text"]
                        and queued.author_text == "readable"
                    )
                    assert (
                        queued.blocks == BLOCKS
                        and queued.post_at == original["post_at"]
                    )
            after = await listing()
            assert {r["id"] for r in after} == {ident, delete_id}
            for original in rows:
                current = next(r for r in after if r["id"] == original["id"])
                assert (
                    current["destination_available"] is False
                    and current["status"] == "failed"
                )
                for key in (
                    "id",
                    "channel_id",
                    "text",
                    "author_text",
                    "blocks",
                    "post_at",
                ):
                    assert current[key] == original[key]
            row = next(r for r in after if r["id"] == ident)
            args = {"id": ident, "revision": row["revision"]}
            assert await listing("xoxp-ben") == []
            for action in ("cancel", "delete"):
                assert not (await post("scheduled-" + action, args, "xoxp-ben"))["ok"]
            for action in ("cancel", "delete"):
                assert not (
                    await post(
                        "scheduled-" + action, args | {"revision": row["revision"] + 1}
                    )
                )["ok"]
            for action in ("send", "reschedule", "update"):
                assert not (
                    await post(
                        "scheduled-" + action,
                        args
                        | {"date": "2026-10-31", "time": "12:15", "draft_revision": 1},
                    )
                )["ok"]
            assert await listing() == after
            recovered = await post("scheduled-cancel", args)
            assert recovered["ok"], recovered
            draft = recovered["draft"]
            assert (
                draft["id"] == ident
                and draft["text"] == "readable"
                and draft["blocks"] == BLOCKS
            )
            assert draft["users"] == [] and all(
                not draft[k] for k in ("channel", "thread_ts", "name", "expected_name")
            )
            assert draft["scheduled_id"] is None and not draft["deleted"]
            assert not (await post("scheduled-cancel", args))["ok"]
            assert (await client.get("/ui/compose-draft", params={"id": ident})).json()[
                "draft"
            ] == draft
            drafts = (await client.get("/ui/compose-drafts")).json()["drafts"]
            assert {d["id"] for d in drafts} == {ident, control}
            assert not (await post("compose-send", draft))["ok"]
            async with app.state.sessions() as session:
                assert len((await session.exec(select(Message))).all()) == count
                assert len((await session.exec(select(Channel))).all()) == channel_count
            other = next(r for r in after if r["id"] == delete_id)
            assert (
                await post(
                    "scheduled-delete", {"id": delete_id, "revision": other["revision"]}
                )
            )["ok"]
            assert await listing() == []
            draft["channel"] = "C0000ENG"
            rerouted = await post("compose-draft", draft)
            assert rerouted["ok"]
            sent = await post("compose-send", rerouted["draft"])
            assert sent["ok"] and sent["message"]["blocks"] == BLOCKS
            assert not (await post("compose-send", rerouted["draft"]))["ok"]
            async with app.state.sessions() as session:
                assert len((await session.exec(select(Message))).all()) == count + 1

    asyncio.run(run())


@pytest.mark.parametrize("legacy_detached", [False, True])
def test_failed_schedule_preserves_working_copy(
    world_url: str, legacy_detached: bool
) -> None:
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

            async def post(path: str, body: dict[str, Any]) -> dict[str, Any]:
                return json_reply(await client.post("/ui/" + path, json=body))

            ident = str(uuid4())
            original = {
                "id": ident,
                "users": [],
                "channel": CHANNEL,
                "name": "",
                "expected_name": "",
                "text": "original",
                "blocks": BLOCKS,
                "revision": 0,
                "deleted": False,
            }
            assert (await post("compose-draft", original))["ok"]
            row = (
                await post(
                    "compose-draft-schedule",
                    {"id": ident, "revision": 1, "date": "2026-10-31", "time": "12:05"},
                )
            )["scheduled"]
            working = (
                await post("scheduled-edit", {"id": ident, "revision": row["revision"]})
            )["draft"]
            latest_blocks = [
                {
                    "type": "rich_text",
                    "elements": [
                        {
                            "type": "rich_text_section",
                            "elements": [{"type": "text", "text": "new rich body"}],
                        }
                    ],
                }
            ]
            working["text"], working["blocks"] = "new author text", latest_blocks
            assert (await post("compose-draft", working))["ok"]
            async with app.state.sessions() as session:
                channel = await session.get(Channel, CHANNEL)
                channel.is_archived = True
                await session.commit()
            async with app.state.sessions() as session:
                await advance_clock(session, 365)
                if legacy_detached:
                    # Preserve recovery for worlds created before failed rows stayed linked.
                    old = await session.get(ComposeDraft, ("U0000ANA", ident))
                    old.scheduled_id, old.scheduled_revision = None, None
                    old.revision += 1
                    await session.commit()
            current = (
                await client.get("/ui/compose-draft", params={"id": ident})
            ).json()["draft"]
            assert current["scheduled_id"] == (None if legacy_detached else ident)
            assert not current["deleted"]
            assert (
                current["text"] == "new author text"
                and current["blocks"] == latest_blocks
            )
            queued = (await client.get("/ui/scheduled")).json()["messages"][0]
            assert (
                queued["status"] == "failed"
                and queued["destination_available"] is False
            )
            args = {
                "id": ident,
                "revision": queued["revision"],
                "draft_revision": current["revision"],
            }
            stale = await post(
                "scheduled-cancel", args | {"draft_revision": current["revision"] - 1}
            )
            assert stale["error"] == "draft_conflict"
            assert (await client.get("/ui/compose-draft", params={"id": ident})).json()[
                "draft"
            ] == current
            assert (await client.get("/ui/scheduled")).json()["messages"] == [queued]
            result = await post("scheduled-cancel", args)
            assert result["ok"], result
            recovered = result["draft"]
            assert (
                recovered["id"] == ident
                and recovered["text"] == "new author text"
                and recovered["blocks"] == latest_blocks
            )
            assert recovered["users"] == [] and all(
                not recovered[k]
                for k in ("channel", "thread_ts", "name", "expected_name")
            )
            assert recovered["scheduled_id"] is None and not recovered["deleted"]
            assert (await client.get("/ui/compose-draft", params={"id": ident})).json()[
                "draft"
            ] == recovered
            assert (await client.get("/ui/scheduled")).json()["messages"] == []

    asyncio.run(run())
