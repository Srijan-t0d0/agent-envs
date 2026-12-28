"""Conversation stars (stars.add with only channel) and per-channel
notification prefs, surfaced in the bootstrap for the sidebar."""

from collections.abc import Iterator
from typing import Any

import pytest
from chatter_client import json_reply
from fastapi.testclient import TestClient

from chatter.ui import create_ui_app

GEN_ROOT = "1793444400.000200"


@pytest.fixture
def ui(world_url: str) -> Iterator[TestClient]:
    with TestClient(create_ui_app(world_url)) as client:
        yield client


def call(client: TestClient, who: str, method: str, **data: Any) -> dict[str, Any]:
    return json_reply(
        client.post(
            f"/api/{method}", headers={"Authorization": f"Bearer xoxp-{who}"}, data=data
        )
    )


def prefs(
    client: TestClient, who: str, body: dict[str, Any] | None = None, **params: Any
) -> dict[str, Any]:
    headers = {"Authorization": f"Bearer xoxp-{who}"}
    if body is None:
        return json_reply(
            client.get("/ui/channel-prefs", headers=headers, params=params)
        )
    return json_reply(client.post("/ui/channel-prefs", headers=headers, json=body))


def bootstrap(client: TestClient, who: str) -> dict[str, Any]:
    return json_reply(
        client.get("/ui/bootstrap", headers={"Authorization": f"Bearer xoxp-{who}"})
    )


def test_star_conversation(ui: TestClient) -> None:
    assert call(ui, "ana", "stars.add", channel="C0000GEN")["ok"]
    assert (
        call(ui, "ana", "stars.add", channel="C0000GEN")["error"] == "already_starred"
    )
    assert call(ui, "ana", "stars.add", channel="D0ANACHO")["ok"]
    # Private channels the user cannot see are not starrable.
    assert (
        call(ui, "ben", "stars.add", channel="C0000LDS")["error"] == "channel_not_found"
    )
    # Message stars still work and coexist.
    assert call(ui, "ana", "stars.add", channel="C0000GEN", timestamp=GEN_ROOT)["ok"]
    items = call(ui, "ana", "stars.list")["items"]
    kinds = [(item["type"], item["channel"]) for item in items]
    assert ("channel", "C0000GEN") in kinds and ("im", "D0ANACHO") in kinds
    assert sum(1 for item in items if item["type"] == "message") == 1
    assert bootstrap(ui, "ana")["starred_channels"] == ["C0000GEN", "D0ANACHO"]
    assert bootstrap(ui, "ben")["starred_channels"] == []
    assert prefs(ui, "ana", channel="C0000GEN")["prefs"]["starred"] is True
    assert call(ui, "ana", "stars.remove", channel="C0000GEN")["ok"]
    assert call(ui, "ana", "stars.remove", channel="C0000GEN")["error"] == "not_starred"
    assert bootstrap(ui, "ana")["starred_channels"] == ["D0ANACHO"]


def test_notification_prefs(ui: TestClient) -> None:
    assert prefs(ui, "ana", channel="C0000GEN")["prefs"] == {
        "channel": "C0000GEN",
        "starred": False,
        "notifications": "default",
        "muted": False,
        "muted_until": None,
        "desktop": True,
        "mobile": True,
        "badge_all": False,
        "follow_threads": False,
    }
    saved = prefs(ui, "ana", {"channel": "C0000GEN", "notifications": "all"})
    assert saved["prefs"]["notifications"] == "all"
    assert (
        prefs(ui, "ana", {"channel": "C0000RND", "muted": True})["prefs"]["muted"]
        is True
    )
    boot = bootstrap(ui, "ana")
    assert boot["muted_channels"] == ["C0000RND"]
    assert boot["channel_notifications"] == {"C0000GEN": "all"}
    listed = prefs(ui, "ana")
    assert listed["muted_channels"] == ["C0000RND"] and listed["starred_channels"] == []
    # Per user.
    assert bootstrap(ui, "ben")["muted_channels"] == []
    assert (
        prefs(ui, "ana", {"channel": "C0000RND", "muted": False})["prefs"]["muted"]
        is False
    )
    assert bootstrap(ui, "ana")["muted_channels"] == []
    assert (
        prefs(ui, "ana", {"channel": "C0000GEN", "notifications": "loud"})["error"]
        == "invalid_arguments"
    )
    assert (
        prefs(ui, "ana", {"channel": "C0000GEN", "muted": "yes"})["error"]
        == "invalid_arguments"
    )
    assert (
        prefs(ui, "ben", {"channel": "C0000LDS", "muted": True})["error"]
        == "channel_not_found"
    )
    assert ui.get("/ui/channel-prefs").status_code == 401
