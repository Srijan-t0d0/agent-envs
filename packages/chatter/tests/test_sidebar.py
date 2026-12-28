"""Seeded DMs (incl. self-DMs) and closing DMs in the sidebar."""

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


def call(client: TestClient, token: str, method: str, **args: Any) -> dict[str, Any]:
    return json_reply(
        client.post(
            f"/api/{method}", json=args, headers={"Authorization": f"Bearer {token}"}
        )
    )


def sidebar(client: TestClient, token: str, **body: Any) -> dict[str, Any]:
    headers = {"Authorization": f"Bearer {token}"}
    if body:
        return json_reply(client.post("/ui/sidebar", json=body, headers=headers))
    return json_reply(client.get("/ui/sidebar", headers=headers))


def test_seeded_dms_and_self_dm(ui: TestClient) -> None:
    listed = call(ui, "xoxp-ana", "conversations.list", types="im,mpim")["channels"]
    assert {item["id"] for item in listed} == {"D000ANA0", "D0ANACHO", "G0ACHDIA"}
    self_dm = call(ui, "xoxp-ana", "conversations.open", users="U0000ANA")
    assert self_dm["channel"]["id"] == "D000ANA0" and self_dm["already_open"]
    one = call(ui, "xoxp-cho", "conversations.open", users="U0000ANA")
    assert one["channel"]["id"] == "D0ANACHO"
    history = call(ui, "xoxp-ana", "conversations.history", channel="D0ANACHO")
    assert [m["user"] for m in history["messages"]] == ["U0000ANA", "U0000CHO"]
    assert (
        call(ui, "xoxp-ben", "conversations.info", channel="D0ANACHO")["error"]
        == "channel_not_found"
    )


def test_close_and_reopen_dm(ui: TestClient) -> None:
    assert sidebar(ui, "xoxp-ana") == {"ok": True, "closed": []}
    assert sidebar(ui, "xoxp-ana", channel="D0ANACHO", closed=True)["closed"] == [
        "D0ANACHO"
    ]
    # Per user: Cho still sees it.
    assert sidebar(ui, "xoxp-cho")["closed"] == []
    # A newer message brings it back.
    call(ui, "xoxp-cho", "chat.postMessage", channel="D0ANACHO", text="ping")
    assert sidebar(ui, "xoxp-ana")["closed"] == []
    assert sidebar(ui, "xoxp-ana", channel="G0ACHDIA", closed=True)["closed"] == [
        "G0ACHDIA"
    ]
    assert sidebar(ui, "xoxp-ana", channel="G0ACHDIA", closed=False)["closed"] == []
    assert (
        sidebar(ui, "xoxp-ana", channel="C0000GEN", closed=True)["error"]
        == "method_not_supported_for_channel_type"
    )
    assert (
        sidebar(ui, "xoxp-ben", channel="D0ANACHO", closed=True)["error"]
        == "channel_not_found"
    )
    assert (
        sidebar(ui, "xoxp-ana", channel="D0ANACHO", closed="yes")["error"]
        == "invalid_arguments"
    )
    assert ui.get("/ui/sidebar").status_code == 401
