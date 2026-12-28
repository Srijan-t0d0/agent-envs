"""Parity batch 6: To-dos vs Saved kinds, Activity DMs/reactions/marking, search filters."""

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from chatter.ui import create_ui_app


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
    who: str,
    path: str,
    body: dict[str, Any] | None = None,
    **params: Any,
) -> dict[str, Any]:
    headers = {"Authorization": f"Bearer xoxp-{who}"}
    if body is None:
        return client.get(path, headers=headers, params=params).json()
    return client.post(path, headers=headers, json=body).json()


def keys(body: dict[str, Any]) -> list[str]:
    return [item["message"]["ts"] for item in body["items"]]


def test_todos_and_saved_are_separate_kinds(ui: TestClient) -> None:
    one = call(ui, "ben", "chat.postMessage", channel="C0000GEN", text="save me")["ts"]
    two = call(ui, "ben", "chat.postMessage", channel="C0000GEN", text="do me")["ts"]
    assert call(ui, "ana", "stars.add", channel="C0000GEN", timestamp=one)["ok"]
    assert call(ui, "ana", "stars.add", channel="C0000GEN", timestamp=two)["ok"]
    # "Add to-do": the item moves to the To-dos kind, in progress.
    assert ui_call(
        ui,
        "ana",
        "/ui/saved-state",
        {"channel": "C0000GEN", "timestamp": two, "completed": False, "todo": True},
    )["ok"]
    saved = ui_call(ui, "ana", "/ui/saved", state="all", kind="saved")
    todos = ui_call(ui, "ana", "/ui/saved", state="in_progress", kind="todo")
    assert keys(saved) == [one] and keys(todos) == [two]
    assert todos["items"][0]["todo"] is True and saved["items"][0]["todo"] is False
    assert todos["counts"] == {"in_progress": 1, "completed": 0}
    # The legacy (kind-less) listing still returns everything.
    assert set(keys(ui_call(ui, "ana", "/ui/saved", state="in_progress"))) == {one, two}

    assert ui_call(
        ui,
        "ana",
        "/ui/saved-state",
        {"channel": "C0000GEN", "timestamp": two, "completed": True},
    )["ok"]
    done = ui_call(ui, "ana", "/ui/saved", state="completed", kind="todo")
    assert keys(done) == [two] and done["counts"] == {"in_progress": 0, "completed": 1}
    # Move a to-do back to Saved without touching completion.
    assert ui_call(
        ui,
        "ana",
        "/ui/saved-state",
        {"channel": "C0000GEN", "timestamp": two, "todo": False},
    )["ok"]
    assert set(keys(ui_call(ui, "ana", "/ui/saved", state="all", kind="saved"))) == {
        one,
        two,
    }
    assert (
        ui_call(
            ui, "ana", "/ui/saved-state", {"channel": "C0000GEN", "timestamp": two}
        )["error"]
        == "invalid_arguments"
    )
    assert (
        ui_call(
            ui,
            "ana",
            "/ui/saved-state",
            {"channel": "C0000GEN", "timestamp": two, "todo": "yes"},
        )["error"]
        == "invalid_arguments"
    )
    assert ui_call(ui, "ana", "/ui/saved", kind="nope")["error"] == "invalid_arguments"
    # Personal: Ben sees none of it.
    assert ui_call(ui, "ben", "/ui/saved", state="all", kind="all")["items"] == []


def test_activity_dms_reactions_and_marking(ui: TestClient) -> None:
    assert ui_call(ui, "ana", "/ui/activity")[
        "ok"
    ]  # first look sets the reactions watermark
    mine = call(ui, "ana", "chat.postMessage", channel="C0000GEN", text="ship it")["ts"]
    assert call(
        ui, "ben", "reactions.add", channel="C0000GEN", timestamp=mine, name="tada"
    )["ok"]
    dm = call(ui, "ben", "conversations.open", users="U0000ANA")["channel"]["id"]
    ping = call(ui, "ben", "chat.postMessage", channel=dm, text="psst")["ts"]
    mention = call(
        ui, "cho", "chat.postMessage", channel="C0000GEN", text="<@U0000ANA> look"
    )["ts"]

    dms = ui_call(ui, "ana", "/ui/activity", filter="dms")["items"]
    assert (dms[0]["kind"], dms[0]["ts"], dms[0]["unread"]) == ("dm", ping, True)
    assert {i["kind"] for i in dms} == {"dm"}
    reactions = ui_call(ui, "ana", "/ui/activity", filter="reactions")["items"]
    # Newest reaction first; seeded reactions predate the watermark, so are read.
    assert (
        reactions[0]["ts"],
        reactions[0]["reaction"],
        reactions[0]["user"],
        reactions[0]["unread"],
    ) == (mine, "tada", "U0000BEN", True)
    assert not any(i["unread"] for i in reactions[1:])
    feed = ui_call(ui, "ana", "/ui/activity")
    assert {i["kind"] for i in feed["items"]} >= {"reaction", "mention"}
    assert all(i["kind"] != "dm" for i in feed["items"])
    assert feed["unread_count"] == 2

    # Per-row read / unread.
    reaction = reactions[0]
    assert (
        ui_call(ui, "ana", "/ui/activity-mark", {"items": [reaction], "read": True})[
            "marked"
        ]
        == 1
    )
    assert not ui_call(ui, "ana", "/ui/activity", filter="reactions")["items"][0][
        "unread"
    ]
    assert ui_call(
        ui, "ana", "/ui/activity-mark", {"items": [reactions[-1]], "read": False}
    )["ok"]
    assert ui_call(ui, "ana", "/ui/activity", filter="reactions")["items"][-1]["unread"]
    assert ui_call(
        ui, "ana", "/ui/activity-mark", {"items": [reaction], "read": False}
    )["ok"]
    assert ui_call(ui, "ana", "/ui/activity", filter="reactions")["items"][0]["unread"]
    item = {"kind": "mention", "channel": "C0000GEN", "ts": mention, "thread_ts": None}
    ui_call(ui, "ana", "/ui/activity-mark", {"items": [item], "read": True})
    rows = {
        i["ts"]: i
        for i in ui_call(ui, "ana", "/ui/activity", filter="mentions")["items"]
    }
    assert rows[mention]["unread"] is False
    ui_call(ui, "ana", "/ui/activity-mark", {"items": [item], "read": False})
    rows = {
        i["ts"]: i
        for i in ui_call(ui, "ana", "/ui/activity", filter="mentions")["items"]
    }
    assert rows[mention]["unread"] is True

    # Mark all read (per tab) and isolation.
    assert ui_call(ui, "ana", "/ui/activity-mark", {"all": True, "filter": "all"})["ok"]
    assert ui_call(ui, "ana", "/ui/activity")["unread_count"] == 0
    assert ui_call(ui, "ana", "/ui/activity", filter="dms")["unread_count"] >= 1
    assert ui_call(ui, "ana", "/ui/activity-mark", {"all": True, "filter": "dms"})["ok"]
    assert ui_call(ui, "ana", "/ui/activity", filter="dms")["unread_count"] == 0
    assert (
        ui_call(ui, "ana", "/ui/activity-mark", {"items": []})["error"]
        == "invalid_arguments"
    )
    assert (
        ui_call(ui, "ana", "/ui/activity", filter="bogus")["error"]
        == "invalid_arguments"
    )
    assert ui_call(ui, "cho", "/ui/activity", filter="reactions")["items"] == []


def test_search_dm_type_includes_me_and_relevance(ui: TestClient) -> None:
    dm = call(ui, "ben", "conversations.open", users="U0000ANA")["channel"]["id"]
    call(ui, "ben", "chat.postMessage", channel=dm, text="zebra notes in a dm")
    call(
        ui,
        "ben",
        "chat.postMessage",
        channel="C0000GEN",
        text="zebra notes for <@U0000ANA>",
    )
    call(
        ui, "cho", "chat.postMessage", channel="C0000GEN", text="notes about the zebra"
    )

    def texts(query: str, **extra: Any) -> list[str]:
        body = call(ui, "ana", "search.messages", query=query, **extra)
        assert body["ok"], body
        return [m["text"] for m in body["messages"]["matches"]]

    assert texts("zebra is:dm") == ["zebra notes in a dm"]
    assert texts("zebra to:me") == [
        "zebra notes for <@U0000ANA>",
        "zebra notes in a dm",
    ]
    assert (
        texts("zebra notes", sort="score", sort_dir="asc")[-1]
        == "notes about the zebra"
    )
    assert texts("zebra notes", sort="score")[0] != "notes about the zebra"
    assert texts("zebra notes")[0] == "notes about the zebra"  # newest first by default
