"""Scheduling a forward: creation, refresh and delivery."""

import asyncio
from typing import Any
from uuid import uuid4

import httpx
from chatter_client import json_reply

from chatter.models import Message, ScheduledMessage
from chatter.scheduling import advance_clock
from chatter.ui import create_ui_app


def save_body(draft: dict[str, Any], **changes: Any) -> dict[str, Any]:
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
    return {**{key: draft[key] for key in keys}, **changes}


def test_atomic_schedule_manual_refresh_and_missing(world_url: str) -> None:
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
                    "/api/chat.postMessage", {"channel": "C0000ENG", "text": "old"}
                )
            )["ts"]
            ident = str(uuid4())
            request = {
                "source_channel": "C0000ENG",
                "source_ts": source,
                "channel": "C0000GEN",
                "id": ident,
                "date": "2026-10-31",
                "time": "12:05",
            }
            assert not (
                await post(
                    "/ui/forward",
                    {key: value for key, value in request.items() if key != "time"},
                )
            )["ok"]
            assert not (await post("/ui/forward", {**request, "remember_time": "yes"}))[
                "ok"
            ]
            assert not (
                await post("/ui/forward", {**request, "id": ident.replace("-", "")})
            )["ok"]
            assert not (await post("/ui/forward", {**request, "message_link": {}}))[
                "ok"
            ]
            assert (await client.get("/ui/scheduled")).json()["messages"] == []
            created = await post("/ui/forward", {**request, "remember_time": True})
            assert created["ok"] and created["scheduled"]["id"] == ident
            assert (await client.get("/ui/scheduled")).json()[
                "recent_custom_time"
            ] == created["scheduled"]["post_at"]
            row = created["scheduled"]
            link = row["message_link"]
            assert (
                link["preview"]["text"] == "old"
                and link["preview"]["origin_deleted"] is False
            )
            assert row["blocks"][-1]["elements"][0]["elements"][0] == {
                "type": "link",
                "url": link["permalink"],
            }
            assert not (await post("/ui/forward", request))["ok"]
            assert (
                await post(
                    "/api/chat.update",
                    {"channel": "C0000ENG", "ts": source, "text": "new"},
                )
            )["ok"]
            listed = (await client.get("/ui/scheduled")).json()["messages"]
            assert listed[0]["message_link"]["preview"]["text"] == "old"
            delivered = await post(
                "/ui/scheduled-send", {"id": ident, "revision": row["revision"]}
            )
            assert (
                delivered["ok"]
                and delivered["message"]["forward_snapshot"]["text"] == "new"
            )
            assert delivered["message"]["message_link"]["preview"] is None
            assert not (
                await post(
                    "/ui/scheduled-send", {"id": ident, "revision": row["revision"]}
                )
            )["ok"]
            second = await post("/ui/forward", {**request, "id": str(uuid4())})
            assert second["ok"]
            assert (
                await post("/api/chat.delete", {"channel": "C0000ENG", "ts": source})
            )["ok"]
            history = (
                await client.get("/ui/history", params={"channel": "C0000GEN"})
            ).json()["messages"]
            frozen = next(
                message
                for message in history
                if message["ts"] == delivered["message"]["ts"]
            )
            assert frozen["forward_snapshot"]["text"] == "new"
            assert frozen["forward_snapshot"]["origin_deleted"] is True
            assert frozen["message_link"]["label"] == "Slack"
            missing = await post(
                "/ui/scheduled-send",
                {
                    "id": second["scheduled"]["id"],
                    "revision": second["scheduled"]["revision"],
                },
            )
            assert missing["ok"] and "forward_snapshot" not in missing["message"]
            assert missing["message"]["message_link"]["label"] == "Private message"

    asyncio.run(run())


def test_autosave_x_clear_and_natural_delivery_preserves_newer_work(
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

            source = (
                await post(
                    "/api/chat.postMessage", {"channel": "C0000ENG", "text": "old"}
                )
            )["ts"]
            ident = str(uuid4())
            row = (
                await post(
                    "/ui/forward",
                    {
                        "source_channel": "C0000ENG",
                        "source_ts": source,
                        "channel": "C0000GEN",
                        "id": ident,
                        "date": "2026-10-31",
                        "time": "12:05",
                        "text": "comment",
                    },
                )
            )["scheduled"]
            draft = (
                await post(
                    "/ui/scheduled-edit", {"id": ident, "revision": row["revision"]}
                )
            )["draft"]
            assert draft["message_link"]["preview"]["text"] == "old"
            forged = await post(
                "/ui/compose-draft",
                {**save_body(draft), "message_link": draft["message_link"]},
            )
            assert forged["error"] == "invalid_arguments"
            disabled = (
                await post(
                    "/ui/compose-draft", save_body(draft, remove_link_preview=True)
                )
            )["draft"]
            assert (
                not disabled["message_link"]["preview_enabled"]
                and disabled["message_link"]["preview"] is None
            )
            assert (await post("/ui/compose-draft", save_body(draft)))[
                "error"
            ] == "draft_conflict"
            assert (
                await post(
                    "/api/chat.update",
                    {"channel": "C0000ENG", "ts": source, "text": "fresh"},
                )
            )["ok"]
            async with app.state.sessions() as session:
                await advance_clock(session, 300)
            recovered = (
                await client.get("/ui/compose-draft", params={"id": ident})
            ).json()["draft"]
            assert (
                recovered["message_link"] == disabled["message_link"]
                and recovered["scheduled_id"] is None
            )
            async with app.state.sessions() as session:
                queue = await session.get(ScheduledMessage, ident)
                delivered = await session.get(Message, ("C0000GEN", queue.posted_ts))
                assert delivered.forward_snapshot["text"] == "fresh"
            cleared = (
                await post(
                    "/ui/compose-draft",
                    save_body(recovered, text="comment", blocks=None),
                )
            )["draft"]
            assert cleared["message_link"] is None

    asyncio.run(run())
