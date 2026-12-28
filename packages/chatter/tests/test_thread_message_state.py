"""Thread parent latest_reply and reply-notification state on own messages."""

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


def history(client: TestClient, token: str) -> dict[str, dict[str, Any]]:
    body = client.get(
        "/ui/history",
        params={"channel": "C0000GEN"},
        headers={"Authorization": f"Bearer {token}"},
    ).json()
    return {message["ts"]: message for message in body["messages"]}


def test_thread_parent_reports_latest_reply(ui: TestClient) -> None:
    root = call(ui, "xoxp-ben", "chat.postMessage", channel="C0000GEN", text="Lunch?")[
        "ts"
    ]
    call(
        ui,
        "xoxp-ana",
        "chat.postMessage",
        channel="C0000GEN",
        thread_ts=root,
        text="Yes",
    )
    last = call(
        ui,
        "xoxp-cho",
        "chat.postMessage",
        channel="C0000GEN",
        thread_ts=root,
        text="Me too",
    )["ts"]
    parent = history(ui, "xoxp-ana")[root]
    assert parent["reply_count"] == 2 and parent["latest_reply"] == last


def test_own_message_without_replies_has_follow_state(ui: TestClient) -> None:
    own = call(
        ui, "xoxp-ana", "chat.postMessage", channel="C0000GEN", text="Status update"
    )["ts"]
    other = call(ui, "xoxp-ben", "chat.postMessage", channel="C0000GEN", text="Hello")[
        "ts"
    ]
    rows = history(ui, "xoxp-ana")
    assert rows[own]["subscribed"] is True
    assert "subscribed" not in rows[other]
    off = ui.post(
        "/ui/thread-subscription",
        json={"channel": "C0000GEN", "thread_ts": own, "following": False},
        headers={"Authorization": "Bearer xoxp-ana"},
    ).json()
    assert off["following"] is False
    assert history(ui, "xoxp-ana")[own]["subscribed"] is False
    # Others never see the viewer's own follow state.
    assert "subscribed" not in history(ui, "xoxp-ben")[own]
