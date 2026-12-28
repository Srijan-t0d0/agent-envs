"""V7 lean: profile edits, status/DND expiry on the world clock, presence, preferences."""

import json
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from test_saved_pins_reminders import advance, call, ui_call

from chatter import seed
from chatter.ui import create_ui_app

NOW = seed.CLOCK_US // 1_000_000


@pytest.fixture
def ui(world_url: str) -> Iterator[TestClient]:
    with TestClient(create_ui_app(world_url)) as client:
        yield client


def set_profile(client: TestClient, who: str, **profile: object) -> dict:
    return call(client, who, "users.profile.set", profile=json.dumps(profile))


def test_profile_set_get_and_authorization(ui: TestClient) -> None:
    result = set_profile(
        ui,
        "ana",
        real_name="Ana Maria Silva",
        display_name="anam",
        title="Staff Engineer",
        pronouns="she/her",
        phone="+1 555-0100",
    )
    assert result["ok"], result
    assert result["profile"]["real_name"] == "Ana Maria Silva"
    profile = call(ui, "ben", "users.profile.get", user="U0000ANA")["profile"]
    assert (profile["display_name"], profile["title"], profile["pronouns"]) == (
        "anam",
        "Staff Engineer",
        "she/her",
    )
    info = call(ui, "ben", "users.info", user="U0000ANA")["user"]
    assert info["real_name"] == "Ana Maria Silva"
    # name/value form
    assert (
        call(ui, "ana", "users.profile.set", name="title", value="Lead")["profile"][
            "title"
        ]
        == "Lead"
    )
    # Bootstrap carries public identity but never private contact fields.
    boot = ui_call(ui, "ben", "/ui/bootstrap")
    ana = next(u for u in boot["users"] if u["id"] == "U0000ANA")
    assert (ana["display_name"], ana["title"], ana["pronouns"]) == (
        "anam",
        "Lead",
        "she/her",
    )
    assert "+1 555-0100" not in json.dumps(boot)
    assert "preferences" in boot and "theme" not in json.dumps(ana)
    # Rejections: other user, unknown field, empty real name, bad phone, bad emoji.
    assert (
        call(
            ui,
            "ben",
            "users.profile.set",
            user="U0000ANA",
            profile=json.dumps({"title": "x"}),
        )["error"]
        == "not_admin"
    )
    assert set_profile(ui, "ana", email="x@y.z")["error"] == "invalid_profile"
    assert set_profile(ui, "ana", real_name=" ")["error"] == "invalid_name_required"
    assert (
        set_profile(ui, "ana", display_name="x" * 81)["error"]
        == "invalid_name_maxlength"
    )
    assert set_profile(ui, "ana", phone="call me")["error"] == "invalid_profile"
    assert (
        set_profile(ui, "ana", status_emoji="smile")["error"]
        == "profile_status_set_failed_not_emoji_syntax"
    )
    assert (
        set_profile(ui, "ana", status_emoji=":nope:")["error"]
        == "profile_status_set_failed_not_valid_emoji"
    )
    assert (
        call(ui, "ana", "users.profile.set", profile="{bad")["error"]
        == "invalid_profile"
    )
    assert (
        call(ui, "ben", "users.profile.get", user="U0000ANA")["profile"]["title"]
        == "Lead"
    )


def test_status_expiry_on_world_clock(ui: TestClient, world_url: str) -> None:
    result = set_profile(
        ui,
        "ana",
        status_text="In a meeting",
        status_emoji=":calendar:",
        status_expiration=NOW + 1800,
    )
    assert result["profile"]["status_expiration"] == NOW + 1800
    advance(world_url, 1799)
    assert (
        call(ui, "ben", "users.profile.get", user="U0000ANA")["profile"]["status_text"]
        == "In a meeting"
    )
    advance(world_url, 1)
    profile = call(ui, "ben", "users.profile.get", user="U0000ANA")["profile"]
    assert (
        profile["status_text"],
        profile["status_emoji"],
        profile["status_expiration"],
    ) == ("", "", 0)
    # Default emoji, don't-clear, and explicit clear.
    assert (
        set_profile(ui, "ana", status_text="Heads down")["profile"]["status_emoji"]
        == ":speech_balloon:"
    )
    advance(world_url, 86400 * 30)
    assert (
        call(ui, "ana", "users.profile.get")["profile"]["status_text"] == "Heads down"
    )
    cleared = set_profile(ui, "ana", status_text="", status_emoji="")["profile"]
    assert (cleared["status_text"], cleared["status_emoji"]) == ("", "")


def test_presence_and_dnd_expiry(ui: TestClient, world_url: str) -> None:
    assert call(ui, "ana", "users.getPresence")["presence"] == "active"
    assert (
        call(ui, "ana", "users.setPresence", presence="busy")["error"]
        == "invalid_presence"
    )
    assert call(ui, "ana", "users.setPresence", presence="away")["ok"]
    mine = call(ui, "ana", "users.getPresence")
    assert (mine["presence"], mine["manual_away"]) == ("away", True)
    assert call(ui, "ben", "users.getPresence", user="U0000ANA") == {
        "ok": True,
        "presence": "away",
    }
    assert call(ui, "ana", "users.setPresence", presence="auto")["ok"]
    assert call(ui, "ben", "users.getPresence", user="U0000ANA")["presence"] == "active"

    assert call(ui, "ana", "dnd.endSnooze")["error"] == "snooze_not_active"
    assert call(ui, "ana", "dnd.setSnooze")["error"] == "missing_argument"
    assert (
        call(ui, "ana", "dnd.setSnooze", num_minutes="soon")["error"]
        == "invalid_arguments"
    )
    snooze = call(ui, "ana", "dnd.setSnooze", num_minutes=60)
    assert (
        snooze["snooze_enabled"],
        snooze["snooze_endtime"],
        snooze["snooze_remaining"],
    ) == (True, NOW + 3600, 3600)
    other = call(ui, "ben", "dnd.info", user="U0000ANA")
    assert other["snooze_enabled"] is True and "snooze_endtime" not in other
    advance(world_url, 3600)
    assert call(ui, "ana", "dnd.info")["snooze_enabled"] is False
    assert call(ui, "ana", "dnd.setSnooze", num_minutes=30)["ok"]
    assert call(ui, "ana", "dnd.endSnooze")["snooze_enabled"] is False
    assert call(ui, "ana", "dnd.info")["snooze_enabled"] is False


def test_preferences_persist_per_user(ui: TestClient) -> None:
    defaults = {
        "theme": "dark",
        "name_display": "real_name",
        "time_format": "12h",
        "notifications": "mentions",
        "mark_read": "where_left",
        "enter_behavior": "send",
        "vip_users": [],
        "timezone": "UTC",
    }
    current = ui_call(ui, "ana", "/ui/preferences")["preferences"]
    assert {k: current[k] for k in defaults} == defaults
    defaults = current
    saved = ui_call(
        ui, "ana", "/ui/preferences", {"theme": "light", "time_format": "24h"}
    )
    assert saved["preferences"] == defaults | {"theme": "light", "time_format": "24h"}
    assert (
        ui_call(ui, "ana", "/ui/preferences", {"theme": "neon"})["error"]
        == "invalid_preference"
    )
    assert (
        ui_call(ui, "ana", "/ui/preferences", {"locale": "fr"})["error"]
        == "invalid_preference"
    )
    assert ui_call(ui, "ana", "/ui/bootstrap")["preferences"]["theme"] == "light"
    assert ui_call(ui, "ben", "/ui/preferences")["preferences"] == defaults
    assert ui.get("/ui/preferences").status_code == 401


def test_batch7_profile_sections(ui: TestClient) -> None:
    profile = set_profile(
        ui,
        "ana",
        about_me="Builds things.",
        start_date="2024-03-01",
        name_pronunciation="AH-nah",
    )["profile"]
    assert (
        profile["about_me"],
        profile["start_date"],
        profile["name_pronunciation"],
    ) == (
        "Builds things.",
        "2024-03-01",
        "AH-nah",
    )
    assert (
        call(ui, "ben", "users.info", user="U0000ANA")["user"]["profile"]["about_me"]
        == "Builds things."
    )
    assert set_profile(ui, "ana", start_date="March 1")["error"] == "invalid_profile"
    assert set_profile(ui, "ana", start_date="")["profile"]["start_date"] == ""


def test_batch7_preference_sections_timezone_and_vip(ui: TestClient) -> None:
    saved = ui_call(
        ui,
        "ana",
        "/ui/preferences",
        {
            "notifications": "all",
            "mark_read": "newest_unread",
            "enter_behavior": "newline",
            "timezone": "America/New_York",
            "vip_users": ["U0000BEN", "U0000BEN"],
        },
    )["preferences"]
    assert saved["notifications"] == "all" and saved["enter_behavior"] == "newline"
    assert saved["timezone"] == "America/New_York" and saved["vip_users"] == [
        "U0000BEN"
    ]
    ana = call(ui, "ben", "users.info", user="U0000ANA")["user"]
    # The world clock is 2026-10-31, still daylight time in New York.
    assert (ana["tz"], ana["tz_label"], ana["tz_offset"]) == (
        "America/New_York",
        "Eastern Daylight Time",
        -4 * 3600,
    )
    for bad in (
        {"timezone": "Mars/Base"},
        {"vip_users": ["U0000ANA"]},
        {"vip_users": ["UNOPE"]},
        {"vip_users": "U0000BEN"},
    ):
        assert (
            ui_call(ui, "ana", "/ui/preferences", bad)["error"] == "invalid_preference"
        )
    assert (
        ui_call(ui, "ana", "/ui/preferences", {"vip_users": []})["preferences"][
            "vip_users"
        ]
        == []
    )
    assert ui_call(ui, "ben", "/ui/preferences")["preferences"]["vip_users"] == []


def test_batch7_workspace_invitations(ui: TestClient) -> None:
    result = ui_call(
        ui,
        "ana",
        "/ui/invite",
        {"emails": ["New.Person@example.test", "new.person@example.test"]},
    )
    assert result["ok"] and len(result["invited"]) == 1
    invited = result["invited"][0]
    assert invited["is_invited_user"] and invited["invited_by"] == "U0000ANA"
    assert invited["invited_at"] == NOW and invited["real_name"] == "new.person"
    members = call(ui, "ana", "users.list")["members"]
    assert any(m["id"] == invited["id"] and m["is_invited_user"] for m in members)
    again = ui_call(ui, "ana", "/ui/invite", {"emails": ["new.person@example.test"]})
    assert again["error"] == "already_invited"
    ana_email = call(ui, "ana", "users.info", user="U0000ANA")["user"]["profile"][
        "email"
    ]
    assert (
        ui_call(ui, "ana", "/ui/invite", {"emails": [ana_email]})["error"]
        == "already_in_team"
    )
    assert (
        ui_call(ui, "ana", "/ui/invite", {"emails": ["nope"]})["error"]
        == "invalid_email"
    )
    assert (
        ui_call(ui, "ana", "/ui/invite", {"emails": []})["error"] == "invalid_arguments"
    )
    assert ui.post("/ui/invite", json={"emails": ["x@y.test"]}).status_code == 401


def test_batch7_emoji_list(ui: TestClient, world_url: str) -> None:
    from sqlalchemy import create_engine
    from sqlmodel import Session

    from chatter.models import Emoji

    listed = call(ui, "ana", "emoji.list")
    # The seeded registry is Slack's standard set only: no custom emoji yet.
    assert (
        listed["ok"] and listed["emoji"] == {} and listed["cache_ts"] == f"{NOW}.000000"
    )
    engine = create_engine(world_url)
    with Session(engine) as session:
        session.add(Emoji(name="shipit"))
        session.commit()
    engine.dispose()
    emoji = call(ui, "ana", "emoji.list")["emoji"]
    assert list(emoji) == ["shipit"] and emoji["shipit"].endswith("/emoji/shipit.png")
    assert call(
        ui,
        "ana",
        "reactions.add",
        channel="C0000GEN",
        timestamp="1793444400.000200",
        name="shipit",
    )["ok"]
