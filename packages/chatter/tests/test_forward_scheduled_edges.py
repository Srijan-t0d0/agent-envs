"""Scheduled forwards: queue, preview and destination edge cases."""

import asyncio
from typing import Any
from uuid import uuid4

import httpx
from chatter_client import json_reply

from chatter.models import Message, ScheduledMessage
from chatter.scheduling import advance_clock
from chatter.ui import create_ui_app


def test_disabled_and_deleted_link_delivery(world_url: str) -> None:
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
                return json_reply(await client.post(path, json=body))

            source = (
                await post(
                    "/api/chat.postMessage", {"channel": "C0000ENG", "text": "secret"}
                )
            )["ts"]
            base = {
                "source_channel": "C0000ENG",
                "source_ts": source,
                "channel": "C0000GEN",
                "date": "2026-10-31",
                "time": "12:05",
            }
            disabled = (await post("/ui/forward", {**base, "id": str(uuid4())}))[
                "scheduled"
            ]
            missing = (await post("/ui/forward", {**base, "id": str(uuid4())}))[
                "scheduled"
            ]
            draft = (
                await post(
                    "/ui/scheduled-edit",
                    {"id": disabled["id"], "revision": disabled["revision"]},
                )
            )["draft"]
            keys = (
                "id",
                "users",
                "channel",
                "name",
                "expected_name",
                "text",
                "blocks",
                "revision",
                "deleted",
            )
            payload = {key: draft[key] for key in keys}
            saved = (
                await post(
                    "/ui/compose-draft", {**payload, "remove_link_preview": True}
                )
            )["draft"]
            updated = (
                await post(
                    "/ui/scheduled-update",
                    {
                        "id": disabled["id"],
                        "revision": disabled["revision"],
                        "draft_revision": saved["revision"],
                    },
                )
            )["scheduled"]
            assert (
                updated["message_link"]["preview"] is None
                and not updated["message_link"]["preview_enabled"]
            )
            assert (
                await post("/api/chat.delete", {"channel": "C0000ENG", "ts": source})
            )["ok"]
            async with app.state.sessions() as session:
                await advance_clock(session, 300)
            async with app.state.sessions() as session:
                for row in (disabled, missing):
                    queued = await session.get(ScheduledMessage, row["id"])
                    assert queued.status == "sent"
                    message = await session.get(Message, ("C0000GEN", queued.posted_ts))
                    assert (
                        message.forward_snapshot is None
                        and message.message_link["preview"] is None
                    )
                missing_row = await session.get(ScheduledMessage, missing["id"])
                message = await session.get(
                    Message, ("C0000GEN", missing_row.posted_ts)
                )
                assert message.message_link["label"] == "Private message"

    asyncio.run(run())


def test_actual_wrapper_label_and_frozen_private_origin(world_url: str) -> None:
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
                path: str, body: dict[str, Any], headers: dict[str, str] | None = None
            ) -> dict[str, Any]:
                return json_reply(await client.post(path, json=body, headers=headers))

            private = (
                await post(
                    "/api/conversations.create",
                    {"name": "private-wrapper-origin", "is_private": True},
                )
            )["channel"]["id"]
            origin = (
                await post(
                    "/api/chat.postMessage",
                    {"channel": private, "text": "frozen original"},
                )
            )["ts"]
            wrapper = await post(
                "/ui/forward",
                {"source_channel": private, "source_ts": origin, "channel": "C0000GEN"},
            )
            assert wrapper["ok"]
            assert (await post("/api/chat.delete", {"channel": private, "ts": origin}))[
                "ok"
            ]
            ben = {"Authorization": "Bearer xoxp-ben"}
            scheduled = await post(
                "/ui/forward",
                {
                    "source_channel": "C0000GEN",
                    "source_ts": wrapper["ts"],
                    "channel": "C0000GEN",
                    "id": str(uuid4()),
                    "date": "2026-10-31",
                    "time": "12:05",
                },
                ben,
            )
            assert scheduled["ok"]
            row = scheduled["scheduled"]
            assert "#general" in row["message_link"]["label"]
            assert row["message_link"]["preview"]["label"] == "Private channel"
            assert row["message_link"]["preview"]["origin_deleted"] is False
            sent = await post(
                "/ui/scheduled-send",
                {"id": row["id"], "revision": row["revision"]},
                ben,
            )
            assert sent["ok"] and "#general" in sent["message"]["message_link"]["label"]
            assert sent["message"]["forward_snapshot"]["text"] == "frozen original"
            assert sent["message"]["forward_snapshot"]["origin_deleted"] is False
            assert sent["message"]["forward_snapshot"]["label"] == "Private channel"
            public = (
                await post("/api/conversations.history", {"channel": "C0000GEN"}, ben)
            )["messages"]
            posted = next(item for item in public if item["ts"] == sent["ts"])
            assert "message_link" not in posted and "forward_snapshot" not in posted
            assert "private-wrapper-origin" not in str(posted)

    asyncio.run(run())


def test_posted_edit_preview_removal_and_link_deletion(world_url: str) -> None:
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
                return json_reply(await client.post(path, json=body))

            source = (
                await post(
                    "/api/chat.postMessage", {"channel": "C0000ENG", "text": "quoted"}
                )
            )["ts"]
            base = {
                "source_channel": "C0000ENG",
                "source_ts": source,
                "channel": "C0000GEN",
                "date": "2026-10-31",
                "time": "12:05",
                "text": "comment",
            }
            for remove in (True, False):
                queued = (await post("/ui/forward", {**base, "id": str(uuid4())}))[
                    "scheduled"
                ]
                sent = await post(
                    "/ui/scheduled-send",
                    {"id": queued["id"], "revision": queued["revision"]},
                )
                link = sent["message"]["message_link"]
                target = {"channel": "C0000GEN", "ts": sent["ts"]}
                change = (
                    {
                        **target,
                        "text": "comment " + link["permalink"],
                        "attachments": [],
                    }
                    if remove
                    else {**target, "text": "comment"}
                )
                assert (await post("/api/chat.update", change))["ok"]
                rows = (
                    await client.get("/ui/history", params={"channel": "C0000GEN"})
                ).json()["messages"]
                item = next(row for row in rows if row["ts"] == sent["ts"])
                assert "forward_snapshot" not in item
                if remove:
                    assert item["message_link"]["preview_enabled"] is False
                else:
                    assert item["message_link"] is None

    asyncio.run(run())


def test_edit_retarget_conflict_cancel_and_unavailable_destination(
    world_url: str,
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
                return json_reply(await client.post(path, json=body))

            dest = (
                await post("/api/conversations.create", {"name": "r12-archive-dest"})
            )["channel"]["id"]
            im = (await post("/api/conversations.open", {"users": "U0000ANA"}))[
                "channel"
            ]["id"]
            source = (
                await post(
                    "/api/chat.postMessage", {"channel": "C0000ENG", "text": "quote"}
                )
            )["ts"]
            base = {
                "source_channel": "C0000ENG",
                "source_ts": source,
                "channel": dest,
                "id": str(uuid4()),
                "date": "2026-10-31",
                "time": "12:05",
            }
            row = (await post("/ui/forward", base))["scheduled"]
            draft = (
                await post(
                    "/ui/scheduled-edit", {"id": row["id"], "revision": row["revision"]}
                )
            )["draft"]
            keys = (
                "id",
                "users",
                "channel",
                "name",
                "expected_name",
                "text",
                "blocks",
                "revision",
                "deleted",
            )
            data = {key: draft[key] for key in keys}
            saved = (await post("/ui/compose-draft", {**data, "channel": im}))["draft"]
            moved = (
                await post(
                    "/ui/scheduled-reschedule",
                    {
                        "id": row["id"],
                        "revision": row["revision"],
                        "date": "2026-10-31",
                        "time": "12:10",
                    },
                )
            )["scheduled"]
            stale = await post(
                "/ui/scheduled-update",
                {
                    "id": row["id"],
                    "revision": row["revision"],
                    "draft_revision": saved["revision"],
                },
            )
            assert stale["error"] == "scheduled_conflict"
            cancel = await post(
                "/ui/scheduled-cancel",
                {
                    "id": row["id"],
                    "revision": moved["revision"],
                    "draft_revision": saved["revision"],
                },
            )
            assert (
                cancel["ok"]
                and cancel["draft"]["channel"] == im
                and cancel["draft"]["message_link"] is not None
            )
            queued = (await post("/ui/forward", {**base, "id": str(uuid4())}))[
                "scheduled"
            ]
            assert (await post("/api/conversations.archive", {"channel": dest}))["ok"]
            async with app.state.sessions() as session:
                await advance_clock(session, 300)
            async with app.state.sessions() as session:
                failed = await session.get(ScheduledMessage, queued["id"])
                assert failed.status == "failed" and failed.message_link is not None
                assert failed.posted_ts is None

    asyncio.run(run())


def test_private_source_url_block_and_joined_destinations(world_url: str) -> None:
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
                return json_reply(await client.post(path, json=body))

            channel = (
                await post(
                    "/api/conversations.create",
                    {"name": "private-r12-source", "is_private": True},
                )
            )["channel"]["id"]
            dest = (
                await post(
                    "/api/conversations.create",
                    {"name": "private-r12-dest", "is_private": True},
                )
            )["channel"]["id"]
            im = (await post("/api/conversations.open", {"users": "U0000ANA"}))[
                "channel"
            ]["id"]
            self_source = (
                await post(
                    "/api/chat.postMessage", {"channel": im, "text": "self quote"}
                )
            )["ts"]
            self_schedule = await post(
                "/ui/forward",
                {
                    "source_channel": im,
                    "source_ts": self_source,
                    "channel": dest,
                    "id": str(uuid4()),
                    "date": "2026-10-31",
                    "time": "12:05",
                },
            )
            assert self_schedule["ok"]
            self_link = self_schedule["scheduled"]["message_link"]
            assert self_link["label"] == "ana with ana"
            assert self_link["preview"]["label"] == "Direct Message"
            source = (
                await post(
                    "/api/chat.postMessage",
                    {"channel": channel, "text": "private quote"},
                )
            )["ts"]
            for target in (dest, im):
                created = await post(
                    "/ui/forward",
                    {
                        "source_channel": channel,
                        "source_ts": source,
                        "channel": target,
                        "id": str(uuid4()),
                        "date": "2026-10-31",
                        "time": "12:05",
                    },
                )
                assert (
                    created["ok"]
                    and created["scheduled"]["message_link"]["preview"]["is_private"]
                )
                assert "private-r12-source" not in str(created["scheduled"]["blocks"])
                sent = await post(
                    "/ui/scheduled-send",
                    {
                        "id": created["scheduled"]["id"],
                        "revision": created["scheduled"]["revision"],
                    },
                )
                assert (
                    sent["ok"]
                    and sent["message"]["forward_snapshot"]["text"] == "private quote"
                )

    asyncio.run(run())
