"""V6 lean: saved items, pins and reminders under the controlled world clock."""

import asyncio
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlmodel.ext.asyncio.session import AsyncSession

from chatter.scheduling import advance_clock
from chatter.ui import create_ui_app

GEN_ROOT = "1793444400.000200"
GEN_REPLY = "1793444460.000300"
LEADS = "1793443200.000100"
RANDOM = "1793439000.000100"


@pytest.fixture
def ui(world_url: str) -> Iterator[TestClient]:
    with TestClient(create_ui_app(world_url)) as client:
        yield client


def call(client: TestClient, who: str, method: str, **data: Any) -> dict[str, Any]:
    return client.post(
        f"/api/{method}", headers={"Authorization": f"Bearer xoxp-{who}"}, data=data
    ).json()


def ui_call(
    client: TestClient,
    user: str,
    path: str,
    body: dict[str, Any] | None = None,
    **params: Any,
) -> dict[str, Any]:
    headers = {"Authorization": f"Bearer xoxp-{user}"}
    if body is None:
        return client.get(path, headers=headers, params=params).json()
    return client.post(path, headers=headers, json=body).json()


def advance(world_url: str, seconds: int) -> None:
    async def run() -> None:
        engine = create_async_engine(world_url)
        try:
            async with async_sessionmaker(engine, class_=AsyncSession)() as session:
                await advance_clock(session, seconds)
        finally:
            await engine.dispose()

    asyncio.run(run())


def starred_ts(client: TestClient, user: str) -> list[str]:
    return [i["message"]["ts"] for i in call(client, user, "stars.list")["items"]]


def test_saved_items_personal_idempotent_and_placeholder(ui: TestClient) -> None:
    assert call(ui, "ana", "stars.add", channel="C0000GEN", timestamp=GEN_ROOT)["ok"]
    assert (
        call(ui, "ana", "stars.add", channel="C0000GEN", timestamp=GEN_ROOT)["error"]
        == "already_starred"
    )
    assert call(ui, "ana", "stars.add", channel="C0000GEN", timestamp=GEN_REPLY)["ok"]
    assert starred_ts(ui, "ana") == [GEN_REPLY, GEN_ROOT]
    assert starred_ts(ui, "ben") == []  # personal
    # Inaccessible targets are rejected; unjoined public channels are allowed.
    assert (
        call(ui, "ben", "stars.add", channel="C0000LDS", timestamp=LEADS)["error"]
        == "channel_not_found"
    )
    assert call(ui, "ana", "stars.add", channel="C0000RND", timestamp=RANDOM)["ok"]
    # Display history marks the viewer's saved messages only.
    gen = ui_call(ui, "ana", "/ui/history", channel="C0000GEN")["messages"]
    assert [m["ts"] for m in gen if m.get("is_starred")] == [GEN_ROOT]
    assert not any(
        m.get("is_starred")
        for m in ui_call(ui, "ben", "/ui/history", channel="C0000GEN")["messages"]
    )
    # Complete / reopen moves between tabs without touching the message.
    body = {"channel": "C0000GEN", "timestamp": GEN_ROOT, "completed": True}
    assert ui_call(ui, "ana", "/ui/saved-state", body)["ok"]
    done = ui_call(ui, "ana", "/ui/saved", state="completed")
    assert [i["message"]["ts"] for i in done["items"]] == [GEN_ROOT]
    assert done["counts"] == {"in_progress": 2, "completed": 1}
    assert ui_call(ui, "ben", "/ui/saved-state", body)["error"] == "not_starred"
    assert ui_call(ui, "ana", "/ui/saved-state", body | {"completed": False})["ok"]
    assert ui_call(ui, "ana", "/ui/saved", state="completed")["items"] == []
    # Deleted and access-lost targets become content-free placeholders.
    ts = call(ui, "ana", "chat.postMessage", channel="C0000LDS", text="private plan")[
        "ts"
    ]
    assert call(ui, "ana", "stars.add", channel="C0000LDS", timestamp=ts)["ok"]
    assert (
        call(ui, "ana", "chat.delete", channel="C0000GEN", ts=GEN_REPLY)["ok"] is False
    )  # not her message
    mine = call(ui, "ana", "chat.postMessage", channel="C0000GEN", text="soon gone")[
        "ts"
    ]
    assert call(ui, "ana", "stars.add", channel="C0000GEN", timestamp=mine)["ok"]
    assert call(ui, "ana", "chat.delete", channel="C0000GEN", ts=mine)["ok"]
    assert call(ui, "ana", "conversations.leave", channel="C0000LDS")["ok"]
    items = {i["message"]["ts"]: i for i in call(ui, "ana", "stars.list")["items"]}
    for gone in (ts, mine):
        assert items[gone]["message"] == {"ts": gone, "unavailable": True}
    listing = str(call(ui, "ana", "stars.list"))
    assert "private plan" not in listing and "soon gone" not in listing
    assert call(ui, "ana", "stars.remove", channel="C0000GEN", timestamp=mine)["ok"]
    assert (
        call(ui, "ana", "stars.remove", channel="C0000GEN", timestamp=mine)["error"]
        == "not_starred"
    )


def test_pins_shared_and_member_only(ui: TestClient) -> None:
    assert call(ui, "cho", "pins.add", channel="C0000GEN", timestamp=GEN_ROOT)["ok"]
    assert (
        call(ui, "ben", "pins.add", channel="C0000GEN", timestamp=GEN_ROOT)["error"]
        == "already_pinned"
    )
    items = call(ui, "ana", "pins.list", channel="C0000GEN")["items"]
    assert [(i["message"]["ts"], i["created_by"]) for i in items] == [
        (GEN_ROOT, "U0000CHO")
    ]
    assert items[0]["message"]["permalink"].endswith(
        "/archives/C0000GEN/p1793444400000200"
    )
    history = ui_call(ui, "dia", "/ui/history", channel="C0000GEN")["messages"]
    pinned = [m for m in history if m.get("pinned_to")]
    assert [(m["ts"], m["pinned_by"]) for m in pinned] == [(GEN_ROOT, "U0000CHO")]
    # Non-members are rejected and state is preserved.
    assert (
        call(ui, "ana", "pins.add", channel="C0000RND", timestamp=RANDOM)["error"]
        == "not_in_channel"
    )
    assert (
        call(ui, "ben", "pins.add", channel="C0000LDS", timestamp=LEADS)["error"]
        == "channel_not_found"
    )
    assert (
        call(ui, "ben", "pins.list", channel="C0000LDS")["error"] == "channel_not_found"
    )
    assert (
        call(ui, "cho", "pins.remove", channel="C0000LDS", timestamp=LEADS)["error"]
        == "channel_not_found"
    )
    assert call(ui, "dia", "pins.remove", channel="C0000GEN", timestamp=GEN_ROOT)["ok"]
    assert (
        call(ui, "dia", "pins.remove", channel="C0000GEN", timestamp=GEN_ROOT)["error"]
        == "no_pin"
    )
    assert call(ui, "ana", "pins.list", channel="C0000GEN")["items"] == []


def slackbot_dm(ui: TestClient, user: str) -> list[str]:
    channels = call(ui, user, "conversations.list", types="im")["channels"]
    texts: list[str] = []
    for channel in channels:
        if channel.get("user") == "USLACKBOT":
            texts += [
                m["text"]
                for m in call(ui, user, "conversations.history", channel=channel["id"])[
                    "messages"
                ]
            ]
    return texts


def test_reminders_fire_once_and_cancelled_never(
    ui: TestClient, world_url: str
) -> None:
    first = call(
        ui, "ana", "reminders.add", text="Ship the release notes", time="in 20 minutes"
    )
    assert first["ok"] and first["reminder"]["time"] == 1_793_448_000 + 1200
    rid = first["reminder"]["id"]
    message = call(
        ui,
        "ana",
        "reminders.add",
        text="this message",
        time="3600",
        channel="C0000GEN",
        ts=GEN_ROOT,
    )["reminder"]
    cancelled = call(
        ui, "ana", "reminders.add", text="never", time=1_793_448_000 + 600
    )["reminder"]["id"]
    assert (
        call(ui, "ana", "reminders.add", text="x", time="whenever")["error"]
        == "cannot_parse"
    )
    assert (
        call(ui, "ana", "reminders.add", text="x", time=1_700_000_000)["error"]
        == "time_in_past"
    )
    assert (
        call(ui, "ana", "reminders.add", text="x", time="in 1 hour", user="U0000BEN")[
            "error"
        ]
        == "cannot_add_others"
    )
    # Ownership: other users cannot see or mutate.
    assert call(ui, "ben", "reminders.info", reminder=rid)["error"] == "not_found"
    assert call(ui, "ben", "reminders.delete", reminder=rid)["error"] == "not_found"
    assert call(ui, "ben", "reminders.list")["reminders"] == []
    assert call(ui, "ana", "reminders.delete", reminder=cancelled)["ok"]
    assert len(call(ui, "ana", "reminders.list")["reminders"]) == 2
    advance(world_url, 1199)  # not yet due
    assert slackbot_dm(ui, "ana") == []
    advance(world_url, 1)
    assert slackbot_dm(ui, "ana") == ["Reminder: Ship the release notes."]
    advance(world_url, 3600)
    advance(world_url, 3600)
    texts = slackbot_dm(ui, "ana")
    assert texts[0].startswith(
        "Reminder: this message.\nhttps://chatter.test/archives/C0000GEN/p"
    )
    assert texts[1:] == [
        "Reminder: Ship the release notes."
    ]  # each fired once; cancelled never
    assert slackbot_dm(ui, "ben") == []
    # Complete is recorded; reschedule re-arms a fired reminder once more.
    assert call(ui, "ana", "reminders.complete", reminder=message["id"])["ok"]
    assert (
        call(ui, "ana", "reminders.info", reminder=message["id"])["reminder"][
            "complete_ts"
        ]
        > 0
    )
    moved = ui_call(
        ui, "ana", "/ui/reminder-reschedule", {"reminder": rid, "time": "in 5 minutes"}
    )
    assert moved["ok"] and moved["reminder"]["complete_ts"] == 0
    advance(world_url, 300)
    advance(world_url, 300)
    assert slackbot_dm(ui, "ana").count("Reminder: Ship the release notes.") == 2
