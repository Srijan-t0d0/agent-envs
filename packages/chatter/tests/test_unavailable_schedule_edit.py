"""Archived scheduled edits stay linked across a failed delivery."""

import asyncio
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import httpx
import pytest
from chatter_client import json_reply
from sqlmodel import select

from chatter.models import Channel, Message, ScheduledMessage
from chatter.scheduling import advance_clock
from chatter.ui import create_ui_app

CHANNEL = "C0000GEN"
TARGET = "C0000ENG"
BLOCKS = [
    {
        "type": "rich_text",
        "elements": [
            {
                "type": "rich_text_section",
                "elements": [{"type": "text", "text": "changed rich body"}],
            }
        ],
    }
]


@pytest.mark.parametrize("recovery", ["reschedule", "editor_send"])
def test_unavailable_edit_survives_due_and_recovers(
    world_url: str, recovery: str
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

            async def rows(token: str = "xoxp-ana") -> list[dict[str, Any]]:
                messages: list[dict[str, Any]] = json_reply(
                    await client.get(
                        "/ui/scheduled", headers={"Authorization": "Bearer " + token}
                    )
                )["messages"]
                return messages

            async def draft() -> dict[str, Any]:
                found: dict[str, Any] = json_reply(
                    await client.get("/ui/compose-draft", params={"id": ident})
                )["draft"]
                return found

            ident = str(uuid4())
            initial: dict[str, Any] = {
                "id": ident,
                "users": [],
                "channel": CHANNEL,
                "name": "",
                "expected_name": "",
                "text": "original",
                "blocks": None,
                "revision": 0,
                "deleted": False,
            }
            assert (await post("compose-draft", initial))["ok"]
            result = await post(
                "compose-draft-schedule",
                {"id": ident, "revision": 1, "date": "2026-10-31", "time": "12:05"},
            )
            assert result["ok"], result
            original = result["scheduled"]
            async with app.state.sessions() as session:
                channel = await session.get(Channel, CHANNEL)
                channel.is_archived = True
                await session.commit()
                count = len((await session.exec(select(Message))).all())

            pending = (await rows())[0]
            assert (
                not pending["destination_available"] and pending["status"] == "pending"
            )
            assert await rows("xoxp-ben") == []
            args = {"id": ident, "revision": pending["revision"]}
            assert not (await post("scheduled-edit", args, "xoxp-ben"))["ok"]
            assert not (
                await post("scheduled-edit", args | {"revision": args["revision"] + 1})
            )["ok"]
            edited = await post("scheduled-edit", args)
            assert edited["ok"], edited
            working = edited["draft"]
            assert working["id"] == ident and working["scheduled_id"] == ident
            assert working["channel"] == "" and working["users"] == []
            working["text"], working["blocks"] = "changed before due", BLOCKS
            working = (await post("compose-draft", working))["draft"]
            assert await draft() == working
            preview = (await rows())[0]
            assert (
                preview["author_text"] == working["text"]
                and preview["blocks"] == BLOCKS
            )
            assert (await client.get("/ui/compose-drafts")).json()["drafts"] == []
            async with app.state.sessions() as session:
                queued = await session.get(ScheduledMessage, ident)
                assert (
                    queued.author_text == original["author_text"]
                    and queued.blocks == original["blocks"]
                )
                await advance_clock(session, 365)

            failed = (await rows())[0]
            assert failed["status"] == "failed" and not failed["destination_available"]
            assert (
                failed["author_text"] == working["text"] and failed["blocks"] == BLOCKS
            )
            assert (await draft())["scheduled_id"] == ident
            assert (await client.get("/ui/compose-drafts")).json()["drafts"] == []
            async with app.state.sessions() as session:
                queued = await session.get(ScheduledMessage, ident)
                assert (
                    queued.channel_id == CHANNEL
                    and queued.post_at == original["post_at"]
                )
                assert (
                    queued.author_text == original["author_text"]
                    and queued.blocks == original["blocks"]
                )
                assert len((await session.exec(select(Message))).all()) == count

            stale = {"id": ident, "revision": pending["revision"]}
            assert not (await post("scheduled-edit", stale))["ok"]
            args = {"id": ident, "revision": failed["revision"]}
            for action in ("send", "reschedule"):
                assert not (
                    await post(
                        "scheduled-" + action,
                        args | {"date": "2026-10-31", "time": "12:15"},
                    )
                )["ok"]
            edited = await post("scheduled-edit", args)
            assert edited["ok"], edited
            working = edited["draft"]
            assert (
                working["scheduled_id"] == ident
                and working["text"] == "changed before due"
                and working["blocks"] == BLOCKS
            )
            assert not (
                await post(
                    "scheduled-update", args | {"draft_revision": working["revision"]}
                )
            )["ok"]
            working["channel"] = TARGET
            working = (await post("compose-draft", working))["draft"]
            action_args = args | {"draft_revision": working["revision"]}
            for bad in (
                action_args | {"revision": failed["revision"] + 1},
                action_args | {"draft_revision": working["revision"] - 1},
            ):
                assert not (
                    await post(
                        "scheduled-"
                        + ("send" if recovery == "editor_send" else "update"),
                        bad,
                    )
                )["ok"]
            assert await draft() == working
            assert (await rows())[0] == failed

            if recovery == "editor_send":
                sent = await post("scheduled-send", action_args)
                assert sent["ok"], sent
                assert sent["message"]["blocks"] == BLOCKS
                assert not (await post("scheduled-send", action_args))["ok"]
                assert await rows() == []
                async with app.state.sessions() as session:
                    assert len((await session.exec(select(Message))).all()) == count + 1
                return

            saved = await post("scheduled-update", action_args)
            assert saved["ok"], saved
            current = saved["scheduled"]
            assert (
                current["status"] == "failed"
                and current["post_at"] == original["post_at"]
            )
            assert (
                current["channel_id"] == TARGET
                and current["author_text"] == working["text"]
                and current["blocks"] == BLOCKS
            )
            assert (
                current["revision"] > failed["revision"] and saved["draft"]["deleted"]
            )
            async with app.state.sessions() as session:
                await advance_clock(session, 0)
                assert len((await session.exec(select(Message))).all()) == count
            future = {"date": "2026-10-31", "time": "12:15"}
            moved = await post(
                "scheduled-reschedule",
                {"id": ident, "revision": current["revision"], **future},
            )
            assert moved["ok"], moved
            current = moved["scheduled"]
            assert current["status"] == "pending" and not current.get("error")
            assert current["post_at"] == int(
                datetime(2026, 10, 31, 12, 15, tzinfo=UTC).timestamp()
            )
            async with app.state.sessions() as session:
                await advance_clock(session, 600)
                assert len((await session.exec(select(Message))).all()) == count + 1
            assert await rows() == []

    asyncio.run(run())


@pytest.mark.parametrize("previously_failed", [False, True])
def test_fresh_edit_rebases_working_copy_after_reschedule(
    world_url: str, previously_failed: bool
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
            initial: dict[str, Any] = {
                "id": ident,
                "users": [],
                "channel": CHANNEL,
                "name": "",
                "expected_name": "",
                "text": "original",
                "blocks": None,
                "revision": 0,
                "deleted": False,
            }
            assert (await post("compose-draft", initial))["ok"]
            row = (
                await post(
                    "compose-draft-schedule",
                    {
                        "id": ident,
                        "revision": 1,
                        "date": "2026-10-31",
                        "time": "12:05",
                    },
                )
            )["scheduled"]
            async with app.state.sessions() as session:
                count = len((await session.exec(select(Message))).all())
                if previously_failed:
                    channel = await session.get(Channel, CHANNEL)
                    channel.is_archived = True
                    await session.commit()
                    await advance_clock(session, 365)
            if previously_failed:
                row = (await client.get("/ui/scheduled")).json()["messages"][0]
                assert row["status"] == "failed"
                working = (
                    await post(
                        "scheduled-edit",
                        {
                            "id": ident,
                            "revision": row["revision"],
                        },
                    )
                )["draft"]
                working["channel"] = TARGET
                working = (await post("compose-draft", working))["draft"]
                saved = await post(
                    "scheduled-update",
                    {
                        "id": ident,
                        "revision": row["revision"],
                        "draft_revision": working["revision"],
                    },
                )
                assert saved["ok"], saved
                row = saved["scheduled"]

            working = (
                await post(
                    "scheduled-edit",
                    {
                        "id": ident,
                        "revision": row["revision"],
                    },
                )
            )["draft"]
            working["text"], working["blocks"] = "live working copy", BLOCKS
            working = (await post("compose-draft", working))["draft"]
            old_args = {
                "id": ident,
                "revision": row["revision"],
                "draft_revision": working["revision"],
            }
            moved = await post(
                "scheduled-reschedule",
                {
                    "id": ident,
                    "revision": row["revision"],
                    "date": "2026-10-31",
                    "time": "12:15",
                },
            )
            assert moved["ok"], moved
            row = moved["scheduled"]
            assert row["status"] == "pending" and row["revision"] > old_args["revision"]
            current_args = old_args | {"revision": row["revision"]}
            for args in (old_args, current_args):
                assert (await post("scheduled-update", args))[
                    "error"
                ] == "scheduled_conflict"
            assert (await client.get("/ui/compose-draft", params={"id": ident})).json()[
                "draft"
            ] == working
            async with app.state.sessions() as session:
                assert len((await session.exec(select(Message))).all()) == count

            edited = await post(
                "scheduled-edit", {"id": ident, "revision": row["revision"]}
            )
            assert edited["ok"], edited
            rebased = edited["draft"]
            assert rebased["id"] == ident and rebased["scheduled_id"] == ident
            assert rebased["scheduled_revision"] == row["revision"]
            assert (
                rebased["text"] == "live working copy" and rebased["blocks"] == BLOCKS
            )
            assert (await post("scheduled-update", current_args))[
                "error"
            ] == "draft_conflict"
            args = current_args | {"draft_revision": rebased["revision"]}
            action = "send" if previously_failed else "update"
            result = await post("scheduled-" + action, args)
            assert result["ok"], result
            if previously_failed:
                assert result["message"]["blocks"] == BLOCKS
                assert not (await post("scheduled-send", args))["ok"]
            else:
                assert result["scheduled"]["author_text"] == rebased["text"]
                assert result["scheduled"]["blocks"] == BLOCKS
            async with app.state.sessions() as session:
                assert len((await session.exec(select(Message))).all()) == count + int(
                    previously_failed
                )

    asyncio.run(run())
