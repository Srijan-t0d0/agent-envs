"""Delete channel, change to private, temporary mute and advanced
notification flags (Details › Settings and the bell's More options)."""

from collections.abc import Iterator
from typing import Any

import pytest
from chatter_client import json_reply
from fastapi.testclient import TestClient

from chatter.ui import create_ui_app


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


def post(
    client: TestClient, who: str, path: str, body: dict[str, Any]
) -> dict[str, Any]:
    return json_reply(
        client.post(path, headers={"Authorization": f"Bearer xoxp-{who}"}, json=body)
    )


def test_delete_channel(ui: TestClient) -> None:
    created = call(ui, "ben", "conversations.create", name="zz-delete")
    cid = created["channel"]["id"]
    assert call(ui, "ben", "chat.postMessage", channel=cid, text="bye")["ok"]
    assert call(ui, "ben", "stars.add", channel=cid)["ok"]
    assert call(ui, "ben", "conversations.invite", channel=cid, users="U0000CHO")["ok"]
    # Only the creator or an admin/owner may delete; #general never.
    assert (
        post(ui, "cho", "/ui/channel-delete", {"channel": cid})["error"]
        == "not_authorized"
    )
    assert (
        post(ui, "ben", "/ui/channel-delete", {"channel": "C0000GEN"})["error"]
        == "cant_delete_general"
    )
    assert post(ui, "ben", "/ui/channel-delete", {"channel": cid}) == {"ok": True}
    assert (
        call(ui, "ben", "conversations.info", channel=cid)["error"]
        == "channel_not_found"
    )
    names = [c["name"] for c in call(ui, "ben", "conversations.list")["channels"]]
    assert "zz-delete" not in names
    # The name is free again.
    assert call(ui, "ben", "conversations.create", name="zz-delete")["ok"]
    assert ui.post("/ui/channel-delete", json={"channel": cid}).status_code == 401


def test_convert_to_private(ui: TestClient) -> None:
    cid = call(ui, "ben", "conversations.create", name="zz-private")["channel"]["id"]
    assert (
        post(ui, "cho", "/ui/channel-convert-private", {"channel": cid})["error"]
        == "not_in_channel"
    )
    result = post(ui, "ben", "/ui/channel-convert-private", {"channel": cid})
    assert result["ok"] and result["channel"]["is_private"] is True
    assert (
        post(ui, "ben", "/ui/channel-convert-private", {"channel": cid})["error"]
        == "already_private"
    )
    # Non-members can no longer see it.
    assert (
        call(ui, "cho", "conversations.info", channel=cid)["error"]
        == "channel_not_found"
    )
    assert (
        post(ui, "ana", "/ui/channel-convert-private", {"channel": "C0000GEN"})["error"]
        == "cant_convert_general"
    )


def test_temporary_mute_and_flags(ui: TestClient) -> None:
    headers = {"Authorization": "Bearer xoxp-ana"}
    saved = post(
        ui, "ana", "/ui/channel-prefs", {"channel": "C0000RND", "mute_for": "1h"}
    )["prefs"]
    assert saved["muted"] is False and saved["muted_until"]
    boot = ui.get("/ui/bootstrap", headers=headers).json()
    assert boot["muted_channels"] == ["C0000RND"]
    tomorrow = post(
        ui, "ana", "/ui/channel-prefs", {"channel": "C0000RND", "mute_for": "tomorrow"}
    )["prefs"]
    assert tomorrow["muted_until"] > saved["muted_until"]
    # Choosing a level clears the temporary mute.
    cleared = post(
        ui, "ana", "/ui/channel-prefs", {"channel": "C0000RND", "muted": False}
    )["prefs"]
    assert cleared["muted_until"] is None
    assert (
        post(ui, "ana", "/ui/channel-prefs", {"channel": "C0000RND", "mute_for": "1y"})[
            "error"
        ]
        == "invalid_arguments"
    )
    flags = post(
        ui,
        "ana",
        "/ui/channel-prefs",
        {"channel": "C0000GEN", "badge_all": True, "desktop": False},
    )["prefs"]
    assert (
        flags["badge_all"] is True
        and flags["desktop"] is False
        and flags["mobile"] is True
    )
    got = ui.get(
        "/ui/channel-prefs", headers=headers, params={"channel": "C0000GEN"}
    ).json()["prefs"]
    assert got["badge_all"] is True and got["follow_threads"] is False
    assert (
        post(ui, "ana", "/ui/channel-prefs", {"channel": "C0000GEN", "mobile": "no"})[
            "error"
        ]
        == "invalid_arguments"
    )
