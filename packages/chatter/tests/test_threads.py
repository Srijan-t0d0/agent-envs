"""Thread follow state, the Threads view and reply_broadcast."""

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


def get(client: TestClient, token: str, path: str, **params: Any) -> dict[str, Any]:
    return json_reply(
        client.get(path, params=params, headers={"Authorization": f"Bearer {token}"})
    )


def post(client: TestClient, token: str, path: str, **body: Any) -> dict[str, Any]:
    return json_reply(
        client.post(path, json=body, headers={"Authorization": f"Bearer {token}"})
    )


def test_follow_state_auto_follow_and_threads_view(ui: TestClient) -> None:
    root = call(
        ui, "xoxp-ben", "chat.postMessage", channel="C0000GEN", text="Retro topics?"
    )["ts"]
    # Ana neither started nor joined it: not followed, not listed.
    state = get(
        ui, "xoxp-ana", "/ui/thread-subscription", channel="C0000GEN", thread_ts=root
    )
    assert state == {
        "ok": True,
        "channel": "C0000GEN",
        "thread_ts": root,
        "following": False,
    }
    # A mention in a reply follows the thread for the mentioned member.
    call(
        ui,
        "xoxp-cho",
        "chat.postMessage",
        channel="C0000GEN",
        thread_ts=root,
        text="<@U0000ANA> thoughts?",
    )
    assert get(
        ui, "xoxp-ana", "/ui/thread-subscription", channel="C0000GEN", thread_ts=root
    )["following"]
    view = get(ui, "xoxp-ana", "/ui/threads")
    listed = [item for item in view["threads"] if item["thread_ts"] == root]
    assert listed and listed[0]["unread_count"] == 1 and listed[0]["reply_count"] == 1
    assert (
        listed[0]["root"]["text"] == "Retro topics?"
        and listed[0]["root"]["subscribed"] is True
    )
    assert view["unread_threads"] >= 1
    # Unfollow: hidden from the view, reported on the root message.
    off = post(
        ui,
        "xoxp-ana",
        "/ui/thread-subscription",
        channel="C0000GEN",
        thread_ts=root,
        following=False,
    )
    assert off["following"] is False
    assert root not in [
        item["thread_ts"] for item in get(ui, "xoxp-ana", "/ui/threads")["threads"]
    ]
    replies = get(ui, "xoxp-ana", "/ui/replies", channel="C0000GEN", ts=root)
    assert replies["messages"][0]["subscribed"] is False
    # Replying follows it again; the own reply leaves it read.
    call(
        ui,
        "xoxp-ana",
        "chat.postMessage",
        channel="C0000GEN",
        thread_ts=root,
        text="On it",
    )
    listed = [
        item
        for item in get(ui, "xoxp-ana", "/ui/threads")["threads"]
        if item["thread_ts"] == root
    ]
    assert listed and listed[0]["unread_count"] == 0
    # Thread "Mark unread" from a reply makes it unread again.
    cho_reply = listed[0]["replies"][0]["ts"]
    assert post(
        ui,
        "xoxp-ana",
        "/ui/thread-unread",
        channel="C0000GEN",
        thread_ts=root,
        ts=cho_reply,
    )["ok"]
    listed = [
        item
        for item in get(ui, "xoxp-ana", "/ui/threads")["threads"]
        if item["thread_ts"] == root
    ]
    assert listed[0]["unread_count"] == 1
    # The root author follows their own thread.
    assert root in [
        item["thread_ts"] for item in get(ui, "xoxp-ben", "/ui/threads")["threads"]
    ]
    # Validation and auth.
    assert (
        post(
            ui,
            "xoxp-ana",
            "/ui/thread-subscription",
            channel="C0000GEN",
            thread_ts=root,
            following="no",
        )["error"]
        == "invalid_arguments"
    )
    assert (
        get(
            ui,
            "xoxp-ana",
            "/ui/thread-subscription",
            channel="C0000RND",
            thread_ts=root,
        )["error"]
        == "not_in_channel"
    )
    assert ui.get("/ui/threads").status_code == 401


def test_reply_broadcast(ui: TestClient) -> None:
    root = call(
        ui, "xoxp-ben", "chat.postMessage", channel="C0000GEN", text="Ship it?"
    )["ts"]
    sent = call(
        ui,
        "xoxp-ana",
        "chat.postMessage",
        channel="C0000GEN",
        thread_ts=root,
        text="Yes",
        reply_broadcast=True,
    )
    assert sent["ok"] and sent["message"]["subtype"] == "thread_broadcast"
    history = call(ui, "xoxp-ben", "conversations.history", channel="C0000GEN")[
        "messages"
    ]
    assert history[0]["ts"] == sent["ts"] and history[0]["thread_ts"] == root
    plain = call(
        ui,
        "xoxp-ana",
        "chat.postMessage",
        channel="C0000GEN",
        thread_ts=root,
        text="Only thread",
    )
    history = call(ui, "xoxp-ben", "conversations.history", channel="C0000GEN")[
        "messages"
    ]
    assert plain["ts"] not in [item["ts"] for item in history]
    assert (
        len(
            call(ui, "xoxp-ben", "conversations.replies", channel="C0000GEN", ts=root)[
                "messages"
            ]
        )
        == 3
    )
    # Thread drafts can be sent with "Also send to #channel".
    headers = {"Authorization": "Bearer xoxp-ana"}
    draft = ui.post(
        "/ui/draft",
        json={
            "channel": "C0000GEN",
            "thread_ts": root,
            "text": "Draft too",
            "revision": 0,
        },
        headers=headers,
    ).json()
    assert draft["ok"], draft
    revision = draft["draft"]["revision"]
    result = post(
        ui,
        "xoxp-ana",
        "/ui/draft-send-broadcast",
        channel="C0000GEN",
        thread_ts=root,
        text="Draft too",
        revision=revision,
    )
    assert result["ok"], result
    assert result["message"]["subtype"] == "thread_broadcast"
    history = call(ui, "xoxp-ben", "conversations.history", channel="C0000GEN")[
        "messages"
    ]
    assert history[0]["ts"] == result["ts"]
    # Scheduled messages still reject it.
    assert (
        call(
            ui,
            "xoxp-ana",
            "chat.scheduleMessage",
            channel="C0000GEN",
            thread_ts=root,
            text="x",
            reply_broadcast=True,
            post_at=1793451600,
        )["error"]
        == "invalid_arguments"
    )
