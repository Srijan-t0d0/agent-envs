"""B4 (AT1/AT2/AT4): free-text to-dos, To-dos Clean up, Activity cleared state."""

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from chatter.ui import create_ui_app
from test_saved_pins_reminders import GEN_ROOT, advance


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


def todos(client: TestClient, who: str = "ana") -> dict[str, Any]:
    return ui_call(client, who, "/ui/saved", state="all", kind="todo")


def test_free_text_todo_with_reminder(ui: TestClient, world_url: str) -> None:
    assert ui_call(ui, "ana", "/ui/todo-add", {"text": "  "})["error"] == "no_text"
    plain = ui_call(ui, "ana", "/ui/todo-add", {"text": "Buy milk"})["id"]
    timed = ui_call(
        ui, "ana", "/ui/todo-add", {"text": "Call Ben", "time": "in 30 minutes"}
    )["id"]
    listing = todos(ui)
    notes = {item["id"]: item for item in listing["items"] if item["type"] == "todo"}
    assert notes[plain]["text"] == "Buy milk" and notes[plain]["due"] == 0
    assert notes[timed]["due"] > 0 and not notes[timed]["overdue"]
    assert listing["counts"]["in_progress"] == 2
    assert ui_call(ui, "ana", "/ui/saved", state="all", kind="saved")["items"] == []
    assert todos(ui, "ben")["items"] == []
    # The reminder is a normal reminder and becomes overdue on the world clock.
    assert any(
        r["text"] == "Call Ben" for r in call(ui, "ana", "reminders.list")["reminders"]
    )
    advance(world_url, 3600)
    assert {i["id"]: i for i in todos(ui)["items"]}[timed]["overdue"]

    assert ui_call(ui, "ana", "/ui/todo-update", {"id": plain, "completed": True})["ok"]
    assert todos(ui)["counts"] == {"in_progress": 1, "completed": 1}
    assert (
        ui_call(ui, "ben", "/ui/todo-update", {"id": plain, "clear": True})["error"]
        == "not_found"
    )
    assert ui_call(ui, "ana", "/ui/todo-update", {"id": timed, "clear": True})["ok"]
    assert [i["id"] for i in todos(ui)["items"]] == [plain]
    assert not any(
        r["text"] == "Call Ben" for r in call(ui, "ana", "reminders.list")["reminders"]
    )


def test_todo_cleanup(ui: TestClient, world_url: str) -> None:
    mine = call(ui, "ana", "chat.postMessage", channel="C0000GEN", text="gone soon")[
        "ts"
    ]
    for ts in (GEN_ROOT, mine):
        assert call(ui, "ana", "stars.add", channel="C0000GEN", timestamp=ts)["ok"]
        ui_call(
            ui,
            "ana",
            "/ui/saved-state",
            {"channel": "C0000GEN", "timestamp": ts, "completed": False, "todo": True},
        )
    note = ui_call(
        ui, "ana", "/ui/todo-add", {"text": "Due soon", "time": "in 10 minutes"}
    )["id"]
    assert (
        ui_call(ui, "ana", "/ui/todo-cleanup", {"action": "clear", "scope": "bogus"})[
            "error"
        ]
        == "invalid_arguments"
    )

    advance(world_url, 3600)
    assert (
        ui_call(
            ui, "ana", "/ui/todo-cleanup", {"action": "complete", "scope": "overdue"}
        )["changed"]
        == 1
    )
    assert {i.get("id"): i["state"] for i in todos(ui)["items"]}[note] == "completed"

    call(ui, "ana", "chat.delete", channel="C0000GEN", ts=mine)
    assert (
        ui_call(ui, "ana", "/ui/todo-cleanup", {"action": "remove_deleted"})["changed"]
        == 1
    )
    assert (
        ui_call(
            ui, "ana", "/ui/todo-cleanup", {"action": "move_to_saved", "scope": "all"}
        )["changed"]
        == 1
    )
    saved = ui_call(ui, "ana", "/ui/saved", state="all", kind="saved")["items"]
    assert [i["message"]["ts"] for i in saved] == [GEN_ROOT]
    assert (
        ui_call(
            ui, "ana", "/ui/todo-cleanup", {"action": "clear", "scope": "completed"}
        )["changed"]
        == 1
    )
    assert todos(ui)["items"] == []


def test_activity_clear_and_clear_before(ui: TestClient) -> None:
    first = call(
        ui, "cho", "chat.postMessage", channel="C0000GEN", text="<@U0000ANA> one"
    )["ts"]
    second = call(
        ui, "cho", "chat.postMessage", channel="C0000GEN", text="<@U0000ANA> two"
    )["ts"]
    feed = {i["ts"]: i for i in ui_call(ui, "ana", "/ui/activity")["items"]}
    unread = ui_call(ui, "ana", "/ui/activity")["unread_count"]
    assert (
        ui_call(ui, "ana", "/ui/activity-clear", {"items": [feed[second]]})["cleared"]
        == 1
    )
    after = ui_call(ui, "ana", "/ui/activity")
    assert second not in {i["ts"] for i in after["items"]} and first in {
        i["ts"] for i in after["items"]
    }
    assert after["unread_count"] == unread - 1
    shown = {
        i["ts"]: i for i in ui_call(ui, "ana", "/ui/activity", cleared="1")["items"]
    }
    assert shown[second]["cleared"] is True and shown[first]["cleared"] is False
    assert ui_call(
        ui, "ana", "/ui/activity-clear", {"items": [feed[second]], "cleared": False}
    )["ok"]
    assert second in {i["ts"] for i in ui_call(ui, "ana", "/ui/activity")["items"]}

    assert ui_call(ui, "ana", "/ui/activity-clear", {"before": first})["ok"]
    remaining = {i["ts"] for i in ui_call(ui, "ana", "/ui/activity")["items"]}
    assert second in remaining and first not in remaining
    assert all(i["ts"] > first for i in ui_call(ui, "ana", "/ui/activity")["items"])
    assert (
        ui_call(ui, "ben", "/ui/activity-clear", {"items": []})["error"]
        == "invalid_arguments"
    )


def test_ui_reminders_carry_message_text(ui: TestClient) -> None:
    ts = call(
        ui, "ben", "chat.postMessage", channel="C0000GEN", text="Remember the demo"
    )["ts"]
    call(
        ui,
        "ana",
        "reminders.add",
        text="this message",
        time="in 1 hour",
        channel="C0000GEN",
        ts=ts,
    )
    call(ui, "ana", "reminders.add", text="stretch", time="in 2 hours")
    rows = {r["text"]: r for r in ui_call(ui, "ana", "/ui/reminders")["reminders"]}
    assert rows["this message"]["message"]["text"] == "Remember the demo"
    assert rows["this message"]["message"]["user"] == "U0000BEN"
    assert "message" not in rows["stretch"]
