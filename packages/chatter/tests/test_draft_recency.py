"""Drafts carry an edit time and list newest-edited first."""

import asyncio
from typing import Any

import httpx
from sqlalchemy import create_engine
from sqlmodel import Session

from chatter.models import Draft, WorldMeta
from chatter.seed import CLOCK_US
from chatter.ui import create_ui_app

ANA = {"Authorization": "Bearer xoxp-ana"}
ROOT = "1793444400.000200"
IDS = [
    "5b0e3f8e-1d3a-4f35-9d8c-000000000001",
    "5b0e3f8e-1d3a-4f35-9d8c-000000000002",
]


def compose(id: str, text: str, revision: int, **extra: Any) -> dict[str, Any]:
    return {
        "id": id,
        "users": [],
        "channel": "",
        "name": "",
        "expected_name": "",
        "text": text,
        "revision": revision,
        "deleted": False,
        **extra,
    }


def test_drafts_order_by_most_recent_content_save(world_url: str) -> None:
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

            async def save(
                channel: str, text: str, revision: int, thread: str = ""
            ) -> dict[str, Any]:
                body = {"channel": channel, "text": text, "revision": revision}
                if thread:
                    body["thread_ts"] = thread
                result = (await client.post("/ui/draft", json=body)).json()
                assert result["ok"] is True, result
                saved: dict[str, Any] = result["draft"]
                return saved

            async def save_compose(payload: dict[str, Any]) -> dict[str, Any]:
                result = (await client.post("/ui/compose-draft", json=payload)).json()
                assert result["ok"] is True, result
                saved: dict[str, Any] = result["draft"]
                return saved

            general = await save("C0000GEN", "general", 0)
            thread = await save("C0000GEN", "thread", 0, ROOT)
            engineering = await save("C0000ENG", "engineering", 0)
            body_only = await save_compose(compose(IDS[0], "no destination", 0))
            recipient = await save_compose(compose(IDS[1], "", 0, users=["U0000BEN"]))
            stamps = [
                general["updated_us"],
                thread["updated_us"],
                engineering["updated_us"],
                body_only["updated_us"],
                recipient["updated_us"],
            ]
            # Frozen world clock: never earlier than it, strictly increasing per user.
            assert stamps[0] >= CLOCK_US
            assert stamps == sorted(set(stamps))

            listed = (await client.get("/ui/drafts")).json()["drafts"]
            assert [(row["channel"], row["thread_ts"]) for row in listed] == [
                ("C0000ENG", ""),
                ("C0000GEN", ROOT),
                ("C0000GEN", ""),
            ]
            assert [row["updated_us"] for row in listed] == stamps[2::-1]

            edited = await save("C0000GEN", "general edited", 1)
            assert edited["updated_us"] > stamps[-1]
            listed = (await client.get("/ui/drafts")).json()["drafts"]
            newest = listed[0]
            assert (newest["channel"], newest["thread_ts"], newest["text"]) == (
                "C0000GEN",
                "",
                "general edited",
            )
            # GET exposes the same field.
            got = (await client.get("/ui/draft", params={"channel": "C0000GEN"})).json()
            assert got["draft"]["updated_us"] == edited["updated_us"]

            # Body-only, no-destination compose draft is kept and listed.
            composed = (await client.get("/ui/compose-drafts")).json()["drafts"]
            assert [row["id"] for row in composed] == [IDS[0]]
            assert composed[0]["users"] == [] and composed[0]["channel"] == ""
            assert composed[0]["text"] == "no destination"
            # Recipient draft gains a body later and moves above the older one.
            later = await save_compose(
                compose(IDS[1], "to ben", recipient["revision"], users=["U0000BEN"])
            )
            assert later["updated_us"] > edited["updated_us"]
            composed = (await client.get("/ui/compose-drafts")).json()["drafts"]
            assert [row["id"] for row in composed] == IDS[::-1]
            assert [row["updated_us"] for row in composed] == [
                later["updated_us"],
                body_only["updated_us"],
            ]

            # An advanced world clock is used directly.
            engine = create_engine(world_url)
            with Session(engine) as session:
                clock = session.get(WorldMeta, "clock_us")
                assert clock is not None
                clock.value = str(CLOCK_US + 3_600_000_000)
                session.add(clock)
                # A legacy row (no recorded edit time) still lists, last.
                legacy = session.get(Draft, ("U0000ANA", "C0000ENG", ""))
                assert legacy is not None
                legacy.updated_us = 0
                session.add(legacy)
                session.commit()
            engine.dispose()
            advanced = await save("C0000GEN", "advanced", thread["revision"], ROOT)
            assert advanced["updated_us"] == CLOCK_US + 3_600_000_000
            listed = (await client.get("/ui/drafts")).json()["drafts"]
            assert [(row["channel"], row["thread_ts"]) for row in listed] == [
                ("C0000GEN", ROOT),
                ("C0000GEN", ""),
                ("C0000ENG", ""),
            ]
            assert listed[-1]["updated_us"] == 0

    asyncio.run(run())
