"""Send an existing thread reply to the channel, or remove its channel copy."""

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


def toggle(client: TestClient, token: str, **body: Any) -> dict[str, Any]:
    return json_reply(
        client.post(
            "/ui/reply-broadcast",
            json=body,
            headers={"Authorization": f"Bearer {token}"},
        )
    )


def history_ts(client: TestClient) -> list[str]:
    rows = call(client, "xoxp-ben", "conversations.history", channel="C0000GEN")[
        "messages"
    ]
    return [row["ts"] for row in rows]


def test_send_reply_to_channel_and_remove_it(ui: TestClient) -> None:
    root = call(ui, "xoxp-ben", "chat.postMessage", channel="C0000GEN", text="Plan?")[
        "ts"
    ]
    reply = call(
        ui,
        "xoxp-ana",
        "chat.postMessage",
        channel="C0000GEN",
        thread_ts=root,
        text="Later",
    )["ts"]
    assert reply not in history_ts(ui)

    sent = toggle(ui, "xoxp-ana", channel="C0000GEN", ts=reply, broadcast=True)
    assert sent["ok"], sent
    assert sent["message"]["subtype"] == "thread_broadcast"
    assert sent["message"]["thread_ts"] == root
    assert reply in history_ts(ui)

    removed = toggle(ui, "xoxp-ana", channel="C0000GEN", ts=reply, broadcast=False)
    assert removed["ok"] and "subtype" not in removed["message"]
    assert reply not in history_ts(ui)
    # The reply stays in its thread either way.
    replies = call(
        ui, "xoxp-ben", "conversations.replies", channel="C0000GEN", ts=root
    )["messages"]
    assert reply in [row["ts"] for row in replies]


def test_reply_broadcast_toggle_validation(ui: TestClient) -> None:
    root = call(ui, "xoxp-ben", "chat.postMessage", channel="C0000GEN", text="Root")[
        "ts"
    ]
    reply = call(
        ui,
        "xoxp-ana",
        "chat.postMessage",
        channel="C0000GEN",
        thread_ts=root,
        text="Mine",
    )["ts"]
    # Only the author, only replies, a boolean flag.
    assert (
        toggle(ui, "xoxp-ben", channel="C0000GEN", ts=reply, broadcast=True)["error"]
        == "cant_update_message"
    )
    assert (
        toggle(ui, "xoxp-ben", channel="C0000GEN", ts=root, broadcast=True)["error"]
        == "not_a_thread_reply"
    )
    assert (
        toggle(ui, "xoxp-ana", channel="C0000GEN", ts=reply, broadcast="yes")["error"]
        == "invalid_arguments"
    )
    assert (
        toggle(ui, "xoxp-ana", channel="C0000GEN", ts="1.000001", broadcast=True)[
            "error"
        ]
        == "message_not_found"
    )
    assert ui.post("/ui/reply-broadcast", json={}).status_code == 401
