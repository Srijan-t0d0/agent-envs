"""Parity2 B5: notification prefs, Channel keywords as mentions, working hours, status pause."""

import json
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from test_saved_pins_reminders import advance, call, ui_call

from chatter.ui import create_ui_app


@pytest.fixture
def ui(world_url: str) -> Iterator[TestClient]:
    with TestClient(create_ui_app(world_url)) as client:
        yield client


def test_new_preferences_defaults_and_validation(ui: TestClient) -> None:
    prefs = ui_call(ui, "ana", "/ui/preferences")["preferences"]
    assert (
        prefs["reminder_time"],
        prefs["work_days"],
        prefs["work_start"],
        prefs["work_end"],
    ) == (
        "09:00",
        "weekdays",
        "09:00",
        "17:00",
    )
    assert prefs["thread_replies"] is True and prefs["keywords"] == ""
    saved = ui_call(
        ui,
        "ana",
        "/ui/preferences",
        {
            "theme": "system",
            "thread_replies": False,
            "keywords": " Launch ,, deploy ",
            "reminder_time": "08:30",
            "work_days": "every_day",
            "work_start": "10:00",
            "home_show": ["unreads", "saved"],
            "sidebar_filter": "unreads",
            "cmd_f_search": True,
        },
    )["preferences"]
    assert saved["keywords"] == "Launch, deploy" and saved["thread_replies"] is False
    assert (saved["theme"], saved["reminder_time"], saved["home_show"]) == (
        "system",
        "08:30",
        ["unreads", "saved"],
    )
    for bad in (
        {"thread_replies": "no"},
        {"keywords": 3},
        {"reminder_time": "08:15"},
        {"work_days": "sometimes"},
        {"home_show": ["nope"]},
        {"keywords": "x" * 1001},
    ):
        assert (
            ui_call(ui, "ana", "/ui/preferences", bad)["error"] == "invalid_preference"
        ), bad
    assert ui_call(ui, "ben", "/ui/preferences")["preferences"]["keywords"] == ""


def test_keywords_count_as_mentions(ui: TestClient) -> None:
    ui_call(ui, "ana", "/ui/preferences", {"keywords": "Launch, rollback"})
    posted = call(
        ui, "ben", "chat.postMessage", channel="C0000GEN", text="the launch is today"
    )
    call(ui, "ben", "chat.postMessage", channel="C0000GEN", text="nothing to see")
    ana = ui_call(ui, "ana", "/ui/updates")["channels"]["C0000GEN"]
    assert ana["mention_count"] == 1
    # Only Ana's keywords: Ben's own counts are unaffected for Cho.
    assert (
        ui_call(ui, "cho", "/ui/updates")["channels"]["C0000GEN"]["mention_count"] == 0
    )
    mentions = ui_call(ui, "ana", "/ui/activity", filter="mentions")["items"]
    assert (mentions[0]["ts"], mentions[0]["kind"]) == (posted["ts"], "mention")
    assert all("nothing to see" != item["text"] for item in mentions)


def test_status_pause_ends_with_status_and_long_snooze(
    ui: TestClient, world_url: str
) -> None:
    assert call(ui, "ana", "dnd.setSnooze", num_minutes=60 * 24 * 10)["snooze_enabled"]
    ui_call(ui, "ana", "/ui/preferences", {"status_pause": True})
    call(
        ui,
        "ana",
        "users.profile.set",
        profile=json.dumps({"status_text": "Focus", "status_emoji": ":headphones:"}),
    )
    assert call(ui, "ana", "dnd.info")["snooze_enabled"]
    call(
        ui,
        "ana",
        "users.profile.set",
        profile=json.dumps({"status_text": "", "status_emoji": ""}),
    )
    assert not call(ui, "ana", "dnd.info")["snooze_enabled"]
    assert ui_call(ui, "ana", "/ui/preferences")["preferences"]["status_pause"] is False
    # Expiry clears the tied pause too.
    call(ui, "ana", "dnd.setSnooze", num_minutes=600)
    ui_call(ui, "ana", "/ui/preferences", {"status_pause": True})
    now = call(ui, "ana", "dnd.info")["snooze_endtime"] - 600 * 60
    call(
        ui,
        "ana",
        "users.profile.set",
        profile=json.dumps({"status_text": "Lunch", "status_expiration": now + 60}),
    )
    advance(world_url, 120)
    assert not call(ui, "ana", "dnd.info")["snooze_enabled"]
