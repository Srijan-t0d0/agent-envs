"""Private scheduling integration against disposable worlds."""

import asyncio
from typing import Any, cast
from uuid import uuid4

import httpx
import pytest
from sqlmodel import select

from chatter.models import Message, ScheduledMessage, User
from chatter.scheduled_ui import local_time
from chatter.scheduling import advance_clock
from chatter.seed import CLOCK_US
from chatter.ui import create_ui_app
from chatter.wire import ApiError
from chatter.world import drop_world, fresh_world

CHANNEL = "C0000GEN"
DATE = "2026-10-31"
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


def compose_body(ident: str, **changes: Any) -> dict[str, Any]:
    return {
        "id": ident,
        "users": [],
        "channel": CHANNEL,
        "name": "",
        "expected_name": "",
        "text": "compose",
        "blocks": None,
        "revision": 0,
        "deleted": False,
        **changes,
    }


def test_recent_custom_time_cross_target() -> None:
    world_url = fresh_world(prune_templates=False)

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
                return cast(
                    dict[str, Any], (await client.post("/ui/" + path, json=body)).json()
                )

            async def recent() -> Any:
                return (await client.get("/ui/scheduled")).json()["recent_custom_time"]

            assert await recent() is None
            saved = await post(
                "draft",
                {
                    "channel": CHANNEL,
                    "text": "readable",
                    "blocks": BLOCKS,
                    "revision": 0,
                },
            )
            assert saved["ok"]
            when = {"date": "2026-11-14", "time": "01:00"}
            created = await post(
                "draft-schedule",
                {
                    "channel": CHANNEL,
                    "revision": saved["draft"]["revision"],
                    **when,
                    "remember_time": True,
                },
            )
            assert created["ok"]
            channel_row = created["scheduled"]
            assert (
                channel_row["channel_id"] == CHANNEL and channel_row["blocks"] == BLOCKS
            )
            timestamp = channel_row["post_at"]
            assert timestamp == 1794618000
            assert await recent() == timestamp
            assert (
                await client.get(
                    "/ui/scheduled", headers={"Authorization": "Bearer xoxp-ben"}
                )
            ).json()["recent_custom_time"] is None

            ident = str(uuid4())
            draft = await post(
                "compose-draft", compose_body(ident, channel="", users=["U0000ANA"])
            )
            assert draft["ok"]
            stale = await post(
                "compose-draft-schedule",
                {
                    "id": ident,
                    "revision": 0,
                    "date": "2026-11-15",
                    "time": "01:00",
                    "remember_time": True,
                },
            )
            assert stale["error"] == "draft_conflict"
            assert await recent() == timestamp
            self_row = await post(
                "compose-draft-schedule",
                {"id": ident, "revision": draft["draft"]["revision"], **when},
            )
            assert self_row["ok"] and self_row["channel"].startswith("D")
            assert self_row["scheduled"]["post_at"] == timestamp
            assert await recent() == timestamp
            for row in (channel_row, self_row["scheduled"]):
                assert (
                    await post(
                        "scheduled-delete",
                        {"id": row["id"], "revision": row["revision"]},
                    )
                )["ok"]
            listed = (await client.get("/ui/scheduled")).json()
            assert (
                listed["messages"] == [] and listed["recent_custom_time"] == timestamp
            )

    try:
        asyncio.run(run())
    finally:
        drop_world(world_url)


def test_draft_consumption_edit_cancel_and_delivery(world_url: str) -> None:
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
                return cast(
                    dict[str, Any], (await client.post("/ui/" + path, json=body)).json()
                )

            root = (
                await client.post(
                    "/api/chat.postMessage", json={"channel": CHANNEL, "text": "root"}
                )
            ).json()["ts"]
            ordinary = await post(
                "draft",
                {"channel": CHANNEL, "text": "ordinary", "blocks": None, "revision": 0},
            )
            thread = await post(
                "draft",
                {
                    "channel": CHANNEL,
                    "thread_ts": root,
                    "text": "readable",
                    "blocks": BLOCKS,
                    "revision": 0,
                },
            )
            assert ordinary["ok"] and thread["ok"]
            bad = await post(
                "draft-schedule",
                {
                    "channel": CHANNEL,
                    "thread_ts": root,
                    "revision": 0,
                    "date": DATE,
                    "time": "12:05",
                },
            )
            assert bad["error"] == "draft_conflict"
            bad = await post(
                "draft-schedule",
                {
                    "channel": CHANNEL,
                    "thread_ts": root,
                    "revision": 1,
                    "date": DATE,
                    "time": "11:59",
                },
            )
            assert bad["error"] == "time_in_past"
            scheduled = await post(
                "draft-schedule",
                {
                    "channel": CHANNEL,
                    "thread_ts": root,
                    "revision": 1,
                    "date": DATE,
                    "time": "12:05",
                    "text": "not saved",
                },
            )
            assert scheduled["ok"] and scheduled["draft"]["text"] == ""
            row = scheduled["scheduled"]
            assert (
                row["thread_ts"] == root
                and row["text"] == "rich body"
                and row["author_text"] == "readable"
            )
            assert (await client.get("/ui/draft", params={"channel": CHANNEL})).json()[
                "draft"
            ]["text"] == "ordinary"
            editing = await post(
                "scheduled-edit", {"id": row["id"], "revision": row["revision"]}
            )
            draft = editing["draft"]
            assert draft["id"] == row["id"] and draft["thread_ts"] == root
            assert (await client.get("/ui/compose-drafts")).json()["drafts"] == []
            draft["text"] = "changed"
            draft["blocks"] = None
            saved = await post("compose-draft", draft)
            assert saved["draft"]["scheduled_id"] == row["id"]
            assert (await post("compose-send", saved["draft"]))[
                "error"
            ] == "draft_conflict"
            cancelled = await post(
                "scheduled-cancel", {"id": row["id"], "revision": row["revision"]}
            )
            assert (
                cancelled["draft"]["id"] == row["id"]
                and cancelled["draft"]["text"] == "changed"
            )
            assert (
                cancelled["draft"]["scheduled_id"] is None
                and cancelled["draft"]["thread_ts"] == root
            )
            assert (await client.get("/ui/compose-drafts")).json()["drafts"][0][
                "id"
            ] == row["id"]
            assert (
                await post(
                    "scheduled-cancel", {"id": row["id"], "revision": row["revision"]}
                )
            )["error"] == "scheduled_not_found"
            assert (await client.get("/ui/draft", params={"channel": CHANNEL})).json()[
                "draft"
            ]["text"] == "ordinary"
            # Another rich scheduled message reaches Message but not the terminal queue copy.
            await post(
                "draft",
                {
                    "channel": CHANNEL,
                    "thread_ts": root,
                    "text": "readable",
                    "blocks": BLOCKS,
                    "revision": 2,
                },
            )
            created = await post(
                "draft-schedule",
                {
                    "channel": CHANNEL,
                    "thread_ts": root,
                    "revision": 3,
                    "date": DATE,
                    "time": "12:05",
                },
            )
            async with app.state.sessions() as session:
                await advance_clock(session, 300)
            async with app.state.sessions() as session:
                queue = await session.get(ScheduledMessage, created["scheduled"]["id"])
                delivered = await session.get(Message, (CHANNEL, queue.posted_ts))
                assert (
                    queue.status == "sent"
                    and queue.text == ""
                    and queue.blocks is None
                    and queue.author_text is None
                )
                assert (
                    delivered.text == "rich body"
                    and delivered.blocks == BLOCKS
                    and delivered.thread_ts == int(root.replace(".", ""))
                )

    asyncio.run(run())


def test_compose_schedule_update_reschedule_send_delete_and_isolation(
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
                return cast(
                    dict[str, Any], (await client.post("/ui/" + path, json=body)).json()
                )

            ident, other = str(uuid4()), str(uuid4())
            assert (await post("compose-draft", compose_body(ident)))["ok"]
            assert (
                await post("compose-draft", compose_body(other, text="independent"))
            )["ok"]
            created = await post(
                "compose-draft-schedule",
                {"id": ident, "revision": 1, "date": DATE, "time": "12:10"},
            )
            assert created["ok"] and created["scheduled"]["id"] == ident
            assert (await client.get("/ui/compose-drafts")).json()["drafts"][0][
                "id"
            ] == other
            row = created["scheduled"]
            edited = await post(
                "scheduled-edit", {"id": ident, "revision": row["revision"]}
            )
            draft = edited["draft"]
            draft["text"] = "edited"
            saved = (await post("compose-draft", draft))["draft"]
            reload = (
                await client.get("/ui/compose-draft", params={"id": ident})
            ).json()["draft"]
            assert reload == saved and reload["scheduled_id"] == ident
            moved = await post(
                "scheduled-reschedule",
                {
                    "id": ident,
                    "revision": row["revision"],
                    "date": DATE,
                    "time": "12:15",
                },
            )
            assert moved["scheduled"]["revision"] == row["revision"] + 1
            conflict = await post(
                "scheduled-update",
                {
                    "id": ident,
                    "revision": row["revision"],
                    "draft_revision": saved["revision"],
                },
            )
            assert conflict["error"] == "scheduled_conflict"
            assert (await client.get("/ui/compose-draft", params={"id": ident})).json()[
                "draft"
            ]["text"] == "edited"
            # Reloading edit retains the working copy; stale link prevents accidentally overwriting the moved queue.
            assert (
                await post(
                    "scheduled-update",
                    {
                        "id": ident,
                        "revision": moved["scheduled"]["revision"],
                        "draft_revision": saved["revision"],
                    },
                )
            )["error"] == "scheduled_conflict"
            cancelled = await post(
                "scheduled-cancel",
                {"id": ident, "revision": moved["scheduled"]["revision"]},
            )
            assert cancelled["draft"]["text"] == "edited"
            ident2 = str(uuid4())
            await post(
                "compose-draft", compose_body(ident2, blocks=BLOCKS, text="readable")
            )
            created = await post(
                "compose-draft-schedule",
                {"id": ident2, "revision": 1, "date": DATE, "time": "12:10"},
            )
            row2 = created["scheduled"]
            sent = await post(
                "scheduled-send", {"id": ident2, "revision": row2["revision"]}
            )
            assert sent["ok"] and sent["message"]["blocks"] == BLOCKS
            assert (
                await post(
                    "scheduled-send", {"id": ident2, "revision": row2["revision"]}
                )
            )["error"] == "scheduled_not_found"
            async with app.state.sessions() as session:
                queue = await session.get(ScheduledMessage, ident2)
                message = await session.get(Message, (CHANNEL, queue.posted_ts))
                assert (
                    queue.text == ""
                    and queue.blocks is None
                    and queue.author_text is None
                )
                assert message.blocks == BLOCKS and message.text == "rich body"
            ident3 = str(uuid4())
            await post("compose-draft", compose_body(ident3))
            row3 = (
                await post(
                    "compose-draft-schedule",
                    {"id": ident3, "revision": 1, "date": DATE, "time": "12:10"},
                )
            )["scheduled"]
            await post("scheduled-edit", {"id": ident3, "revision": row3["revision"]})
            assert (
                await post(
                    "scheduled-delete", {"id": ident3, "revision": row3["revision"]}
                )
            )["ok"]
            assert (
                await post(
                    "scheduled-delete", {"id": ident3, "revision": row3["revision"]}
                )
            )["error"] == "scheduled_not_found"
            assert (
                await client.get("/ui/compose-draft", params={"id": ident3})
            ).json()["draft"]["deleted"]
            public = (
                await client.post(
                    "/api/chat.scheduleMessage",
                    json={
                        "channel": CHANNEL,
                        "text": "api",
                        "post_at": CLOCK_US // 1_000_000 + 600,
                    },
                )
            ).json()
            assert public["ok"] and public["message"]["type"] == "delayed_message"
            assert "ts" not in public["message"]
            assert (await client.get("/ui/scheduled")).json()["messages"] == []
            malformed = (
                await client.post(
                    "/api/chat.scheduleMessage",
                    json={"channel": CHANNEL, "text": "x", "post_at": 1.5},
                )
            ).json()
            assert malformed["error"] == "invalid_time"

    asyncio.run(run())


def test_working_update_and_concurrent_slot_send(world_url: str) -> None:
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
                return cast(
                    dict[str, Any], (await client.post("/ui/" + path, json=body)).json()
                )

            ident = str(uuid4())
            await post("compose-draft", compose_body(ident))
            row = (
                await post(
                    "compose-draft-schedule",
                    {"id": ident, "revision": 1, "date": DATE, "time": "12:10"},
                )
            )["scheduled"]
            public = (
                await client.post("/api/chat.scheduledMessages.list", json={})
            ).json()
            assert public["scheduled_messages"] == []
            edit = (
                await post("scheduled-edit", {"id": ident, "revision": row["revision"]})
            )["draft"]
            edit["text"] = "updated body"
            edit = (await post("compose-draft", edit))["draft"]
            updated = await post(
                "scheduled-update",
                {
                    "id": ident,
                    "revision": row["revision"],
                    "draft_revision": edit["revision"],
                },
            )
            assert (
                updated["ok"]
                and updated["scheduled"]["text"] == "updated body"
                and updated["draft"]["deleted"]
            )
            edit = (
                await post(
                    "scheduled-edit",
                    {"id": ident, "revision": updated["scheduled"]["revision"]},
                )
            )["draft"]
            edit["text"] = "send edited"
            edit = (await post("compose-draft", edit))["draft"]
            sent = await post(
                "scheduled-send",
                {
                    "id": ident,
                    "revision": updated["scheduled"]["revision"],
                    "draft_revision": edit["revision"],
                },
            )
            assert (
                sent["ok"]
                and sent["message"]["text"] == "send edited"
                and sent["draft"]["deleted"]
            )
            slot = {"channel": CHANNEL, "text": "race", "blocks": None, "revision": 0}
            saved = (await post("draft", slot))["draft"]
            one, two = await asyncio.wait_for(
                asyncio.gather(
                    post("draft-send", saved),
                    post(
                        "draft-schedule",
                        {
                            "channel": CHANNEL,
                            "revision": saved["revision"],
                            "date": DATE,
                            "time": "12:10",
                        },
                    ),
                ),
                timeout=5,
            )
            assert sum(result["ok"] for result in (one, two)) == 1
            assert (
                next(result for result in (one, two) if not result["ok"])["error"]
                == "draft_conflict"
            )
            async with app.state.sessions() as session:
                messages = (
                    await session.exec(select(Message).where(Message.text == "race"))
                ).all()
                scheduled = (
                    await session.exec(
                        select(ScheduledMessage).where(
                            ScheduledMessage.text == "race",
                            ScheduledMessage.status == "pending",
                        )
                    )
                ).all()
                assert len(messages) + len(scheduled) == 1

    asyncio.run(run())


def test_cancel_requeue_self_dm_and_delivery_recovers_working_copy(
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
                return cast(
                    dict[str, Any], (await client.post("/ui/" + path, json=body)).json()
                )

            ident = str(uuid4())
            await post(
                "compose-draft", compose_body(ident, channel="", users=["U0000ANA"])
            )
            created = await post(
                "compose-draft-schedule",
                {"id": ident, "revision": 1, "date": DATE, "time": "12:05"},
            )
            assert created["ok"] and created["channel"].startswith("D")
            row = created["scheduled"]
            working = (
                await post("scheduled-edit", {"id": ident, "revision": row["revision"]})
            )["draft"]
            working["text"] = "recoverable edit"
            working = (await post("compose-draft", working))["draft"]
            moved = (
                await post(
                    "scheduled-reschedule",
                    {
                        "id": ident,
                        "revision": row["revision"],
                        "date": DATE,
                        "time": "12:06",
                    },
                )
            )["scheduled"]
            cancelled = await post(
                "scheduled-cancel",
                {
                    "id": ident,
                    "revision": moved["revision"],
                    "draft_revision": working["revision"],
                },
            )
            assert cancelled["draft"]["text"] == "recoverable edit"
            requeued = await post(
                "compose-draft-schedule",
                {
                    "id": ident,
                    "revision": cancelled["draft"]["revision"],
                    "date": DATE,
                    "time": "12:05",
                },
            )
            assert requeued["ok"] and requeued["scheduled"]["id"] == ident
            assert requeued["scheduled"]["revision"] > moved["revision"]
            assert (
                requeued["scheduled"]["scheduled_message_id"]
                != row["scheduled_message_id"]
            )
            stale = await post(
                "scheduled-delete", {"id": ident, "revision": row["revision"]}
            )
            assert stale["error"] == "scheduled_conflict"
            row = requeued["scheduled"]
            working = (
                await post("scheduled-edit", {"id": ident, "revision": row["revision"]})
            )["draft"]
            working["text"] = "unsent changes"
            await post("compose-draft", working)
            async with app.state.sessions() as session:
                await advance_clock(session, 300)
            drafts = (await client.get("/ui/compose-drafts")).json()["drafts"]
            recovered = next(d for d in drafts if d["id"] == ident)
            assert (
                recovered["text"] == "unsent changes"
                and recovered["scheduled_id"] is None
            )

    asyncio.run(run())


def test_unrelated_compose_collision_is_not_overwritten(world_url: str) -> None:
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
                return cast(
                    dict[str, Any], (await client.post("/ui/" + path, json=body)).json()
                )

            await post(
                "draft",
                {
                    "channel": CHANNEL,
                    "text": "scheduled",
                    "blocks": None,
                    "revision": 0,
                },
            )
            row = (
                await post(
                    "draft-schedule",
                    {"channel": CHANNEL, "revision": 1, "date": DATE, "time": "12:10"},
                )
            )["scheduled"]
            existing = (
                await post("compose-draft", compose_body(row["id"], text="unrelated"))
            )["draft"]
            conflict = await post(
                "scheduled-cancel", {"id": row["id"], "revision": row["revision"]}
            )
            assert (
                conflict["error"] == "draft_conflict"
                and conflict["draft"]["text"] == "unrelated"
            )
            assert (
                await client.get("/ui/compose-draft", params={"id": row["id"]})
            ).json()["draft"] == existing
            assert (await client.get("/ui/scheduled")).json()["messages"][0][
                "text"
            ] == "scheduled"
            denied = await client.post(
                "/ui/scheduled-delete",
                headers={"Authorization": "Bearer xoxp-ben"},
                json={"id": row["id"], "revision": row["revision"]},
            )
            assert denied.json()["error"] == "scheduled_not_found"

    asyncio.run(run())


@pytest.mark.parametrize("delivery", ["row", "clock"])
@pytest.mark.parametrize("changed", [False, True])
def test_delivery_consumes_unchanged_working_copy(
    world_url: str, delivery: str, changed: bool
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
                return cast(
                    dict[str, Any], (await client.post("/ui/" + path, json=body)).json()
                )

            ident = str(uuid4())
            await post(
                "compose-draft", compose_body(ident, text="readable", blocks=BLOCKS)
            )
            row = (
                await post(
                    "compose-draft-schedule",
                    {"id": ident, "revision": 1, "date": DATE, "time": "12:05"},
                )
            )["scheduled"]
            draft = (
                await post("scheduled-edit", {"id": ident, "revision": row["revision"]})
            )["draft"]
            if changed:
                draft["text"] = "unsent edit"
                draft["blocks"] = None
                assert (await post("compose-draft", draft))["ok"]
            if delivery == "row":
                assert (
                    await post(
                        "scheduled-send", {"id": ident, "revision": row["revision"]}
                    )
                )["ok"]
            else:
                async with app.state.sessions() as session:
                    await advance_clock(session, 300)
            listed = (await client.get("/ui/compose-drafts")).json()["drafts"]
            if changed:
                assert (
                    len(listed) == 1
                    and listed[0]["text"] == "unsent edit"
                    and listed[0]["scheduled_id"] is None
                )
            else:
                assert listed == []
                draft = (
                    await client.get("/ui/compose-draft", params={"id": ident})
                ).json()["draft"]
                assert (
                    draft["deleted"] and not draft["text"] and draft["blocks"] is None
                )
            async with app.state.sessions() as session:
                queued = await session.get(ScheduledMessage, ident)
                message = await session.get(Message, (CHANNEL, queued.posted_ts))
                assert (
                    queued.status == "sent"
                    and queued.text == ""
                    and queued.blocks is None
                    and queued.author_text is None
                )
                assert message.text == "rich body" and message.blocks == BLOCKS

    asyncio.run(run())


def test_foreign_and_pending_queue_collisions_preserve_drafts(world_url: str) -> None:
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
                return cast(
                    dict[str, Any],
                    (
                        await client.post(
                            "/ui/" + path,
                            json=body,
                            headers={"Authorization": "Bearer " + token},
                        )
                    ).json(),
                )

            await post(
                "draft",
                {
                    "channel": CHANNEL,
                    "text": "original queue",
                    "blocks": None,
                    "revision": 0,
                },
            )
            row = (
                await post(
                    "draft-schedule",
                    {"channel": CHANNEL, "revision": 1, "date": DATE, "time": "12:10"},
                )
            )["scheduled"]
            ident = row["id"]
            await post("compose-draft", compose_body(ident, text="own competing draft"))
            pending = await post(
                "compose-draft-schedule",
                {"id": ident, "revision": 1, "date": DATE, "time": "12:10"},
            )
            assert (
                pending["error"] == "scheduled_conflict"
                and pending["scheduled"]["text"] == "original queue"
            )
            await post(
                "compose-draft", compose_body(ident, text="foreign draft"), "xoxp-ben"
            )
            foreign = await post(
                "compose-draft-schedule",
                {"id": ident, "revision": 1, "date": DATE, "time": "12:10"},
                "xoxp-ben",
            )
            assert (
                foreign["error"] == "invalid_arguments" and "scheduled" not in foreign
            )
            for token, expected in [
                ("xoxp-ana", "own competing draft"),
                ("xoxp-ben", "foreign draft"),
            ]:
                got = (
                    await client.get(
                        "/ui/compose-draft",
                        params={"id": ident},
                        headers={"Authorization": "Bearer " + token},
                    )
                ).json()["draft"]
                assert got["text"] == expected and not got["deleted"]
            async with app.state.sessions() as session:
                queued = await session.get(ScheduledMessage, ident)
                assert (
                    queued.user_id == "U0000ANA"
                    and queued.text == "original queue"
                    and queued.status == "pending"
                )
                queued.status = "cancelled"
                await session.commit()
            foreign_terminal = await post(
                "compose-draft-schedule",
                {"id": ident, "revision": 1, "date": DATE, "time": "12:10"},
                "xoxp-ben",
            )
            assert foreign_terminal["error"] == "invalid_arguments"
            async with app.state.sessions() as session:
                queued = await session.get(ScheduledMessage, ident)
                assert queued.user_id == "U0000ANA" and queued.status == "cancelled"
                assert queued.text == "original queue"

    asyncio.run(run())


def test_cancelled_thread_draft_reroute_clears_thread(world_url: str) -> None:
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
                return cast(
                    dict[str, Any], (await client.post("/ui/" + path, json=body)).json()
                )

            root = (
                await client.post(
                    "/api/chat.postMessage",
                    json={"channel": CHANNEL, "text": "original root"},
                )
            ).json()["ts"]
            root_us = int(root.replace(".", ""))
            async with app.state.sessions() as session:
                session.add(
                    Message(
                        channel_id="C0000ENG",
                        ts=root_us,
                        user_id="U0000ANA",
                        text="unrelated root",
                    )
                )
                await session.commit()
            await post(
                "draft",
                {
                    "channel": CHANNEL,
                    "thread_ts": root,
                    "revision": 0,
                    "text": "thread draft",
                    "blocks": None,
                },
            )
            row = (
                await post(
                    "draft-schedule",
                    {
                        "channel": CHANNEL,
                        "thread_ts": root,
                        "revision": 1,
                        "date": DATE,
                        "time": "12:05",
                    },
                )
            )["scheduled"]
            draft = (
                await post(
                    "scheduled-cancel", {"id": row["id"], "revision": row["revision"]}
                )
            )["draft"]
            assert draft["thread_ts"] == root
            draft["text"] = "autosaved"
            draft["thread_ts"] = "client value ignored"
            draft = (await post("compose-draft", draft))["draft"]
            assert draft["thread_ts"] == root
            draft["channel"] = "C0000ENG"
            draft = (await post("compose-draft", draft))["draft"]
            assert draft["thread_ts"] == ""
            sent = await post("compose-send", draft)
            assert (
                sent["ok"]
                and sent["channel"] == "C0000ENG"
                and "thread_ts" not in sent["message"]
            )
            async with app.state.sessions() as session:
                message = await session.get(
                    Message, ("C0000ENG", int(sent["ts"].replace(".", "")))
                )
                assert (
                    message is not None
                    and message.thread_ts is None
                    and message.text == "autosaved"
                )

    asyncio.run(run())


def test_timezone_strict_and_dst() -> None:
    user = User(id="u", name="u", real_name="u", tz="America/New_York")
    with pytest.raises(ApiError) as gap:
        local_time(user, {"date": "2026-03-08", "time": "02:30"})
    assert gap.value.code == "invalid_time"
    with pytest.raises(ApiError) as malformed:
        local_time(user, {"date": "2026-1-01", "time": "02:30"})
    assert malformed.value.code == "invalid_arguments"
    assert local_time(user, {"date": "2026-03-08", "time": "03:30"}) == 1772955000
    assert local_time(user, {"date": "2026-11-01", "time": "01:30"}) == 1793511000
