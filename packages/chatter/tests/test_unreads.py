"""Per-user read markers, conversations.mark and the Activity feed."""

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


def ui_get(client: TestClient, token: str, path: str) -> dict[str, Any]:
    return json_reply(client.get(path, headers={"Authorization": f"Bearer {token}"}))


def state(client: TestClient, token: str, channel: str) -> dict[str, Any]:
    found: dict[str, Any] = ui_get(client, token, "/ui/updates")["channels"][channel]
    return found


def test_read_state_mark_and_isolation(ui: TestClient) -> None:
    info = call(ui, "xoxp-ana", "conversations.info", channel="C0000GEN")["channel"]
    # Seeded boundary defaults to Ana's own latest root message.
    assert info["last_read"] == "1793440800.000100"
    assert info["unread_count"] == 2
    assert state(ui, "xoxp-ana", "C0000ENG")["unread_count"] == 0

    posted = call(
        ui, "xoxp-ben", "chat.postMessage", channel="C0000GEN", text="hey <@U0000ANA>"
    )
    ana = state(ui, "xoxp-ana", "C0000GEN")
    assert (ana["unread_count"], ana["mention_count"], ana["latest"]) == (
        3,
        1,
        posted["ts"],
    )
    assert state(ui, "xoxp-ben", "C0000GEN")["unread_count"] == 0  # posting reads

    assert call(
        ui, "xoxp-ana", "conversations.mark", channel="C0000GEN", ts=posted["ts"]
    ) == {"ok": True}
    info = call(ui, "xoxp-ana", "conversations.info", channel="C0000GEN")["channel"]
    assert (info["last_read"], info["unread_count"]) == (posted["ts"], 0)
    assert state(ui, "xoxp-ana", "C0000GEN")["mention_count"] == 0
    # Another identity's boundary is untouched.
    assert state(ui, "xoxp-cho", "C0000GEN")["unread_count"] > 0

    # Mark unread: move the boundary back to just before the message.
    micros = int(posted["ts"].replace(".", "")) - 1
    before = f"{micros // 1_000_000}.{micros % 1_000_000:06d}"
    assert call(
        ui, "xoxp-ana", "conversations.mark", channel="C0000GEN", ts=before
    ) == {"ok": True}
    ana = state(ui, "xoxp-ana", "C0000GEN")
    assert (ana["last_read"], ana["unread_count"], ana["mention_count"]) == (
        before,
        1,
        1,
    )

    assert (
        call(ui, "xoxp-ana", "conversations.mark", channel="C0000GEN", ts="nope")[
            "error"
        ]
        == "invalid_timestamp"
    )
    assert (
        call(ui, "xoxp-ana", "conversations.mark", channel="C0000RND", ts=before)[
            "error"
        ]
        == "not_in_channel"
    )
    assert (
        call(ui, "xoxp-cho", "conversations.mark", channel="C0000LDS", ts=before)[
            "error"
        ]
        == "channel_not_found"
    )
    assert (
        call(ui, "xoxp-ana", "conversations.mark", channel="C0000GEN")["error"]
        == "missing_argument"
    )


def test_dm_unreads_count_as_mentions(ui: TestClient) -> None:
    dm = call(ui, "xoxp-ben", "conversations.open", users="U0000ANA")["channel"]["id"]
    call(ui, "xoxp-ben", "chat.postMessage", channel=dm, text="ping")
    call(ui, "xoxp-ben", "chat.postMessage", channel=dm, text="ping again")
    ana = state(ui, "xoxp-ana", dm)
    assert (ana["unread_count"], ana["mention_count"]) == (2, 2)


def test_activity_mentions_and_thread_replies(ui: TestClient) -> None:
    mention = call(
        ui,
        "xoxp-ben",
        "chat.postMessage",
        channel="C0000GEN",
        text="<@U0000ANA> review?",
    )
    # Ana replied in this engineering thread in the seed, so she follows it.
    reply = call(
        ui,
        "xoxp-ben",
        "chat.postMessage",
        channel="C0000ENG",
        thread_ts="1793445000.000200",
        text="confirmed fixed",
    )
    # A thread Ana never took part in is not her activity.
    call(
        ui,
        "xoxp-cho",
        "chat.postMessage",
        channel="C0000GEN",
        thread_ts="1793446200.000500",
        text="pizza",
    )

    feed = ui_get(ui, "xoxp-ana", "/ui/activity")
    entries = {
        (item["kind"], item["channel"], item["ts"], item["thread_ts"], item["unread"])
        for item in feed["items"]
    }
    assert ("mention", "C0000GEN", mention["ts"], None, True) in entries
    assert (
        "thread_reply",
        "C0000ENG",
        reply["ts"],
        "1793445000.000200",
        True,
    ) in entries
    assert all(item["text"] != "pizza" for item in feed["items"])
    assert feed["unread_count"] == 2
    assert ui_get(ui, "xoxp-ana", "/ui/updates")["activity_unread"] == 2

    mentions = ui_get(ui, "xoxp-ana", "/ui/activity?filter=mentions")["items"]
    threads = ui_get(ui, "xoxp-ana", "/ui/activity?filter=threads")["items"]
    assert [item["ts"] for item in mentions] == [mention["ts"]]
    assert [item["ts"] for item in threads] == [reply["ts"]]

    # Opening the thread marks its replies read; opening the channel reads the mention.
    marked = ui.post(
        "/ui/thread-mark",
        json={"channel": "C0000ENG", "thread_ts": "1793445000.000200"},
        headers={"Authorization": "Bearer xoxp-ana"},
    ).json()
    assert marked == {"ok": True, "last_read": reply["ts"]}
    call(ui, "xoxp-ana", "conversations.mark", channel="C0000GEN", ts=mention["ts"])
    feed = ui_get(ui, "xoxp-ana", "/ui/activity")
    assert feed["unread_count"] == 0
    assert all(not item["unread"] for item in feed["items"])
    # Ben's activity is his own.
    assert all(
        item["user"] != "U0000BEN"
        for item in ui_get(ui, "xoxp-ben", "/ui/activity")["items"]
    )


def test_broadcast_replies_count_as_channel_unreads(ui: TestClient) -> None:
    before = state(ui, "xoxp-ana", "C0000GEN")
    root = "1793446200.000500"
    # A plain thread reply stays out of the channel's unread count.
    call(
        ui,
        "xoxp-ben",
        "chat.postMessage",
        channel="C0000GEN",
        thread_ts=root,
        text="quiet reply",
    )
    assert state(ui, "xoxp-ana", "C0000GEN")["unread_count"] == before["unread_count"]
    # "Also send to #channel" (thread_broadcast) counts, mentions included.
    sent = call(
        ui,
        "xoxp-ben",
        "chat.postMessage",
        channel="C0000GEN",
        thread_ts=root,
        reply_broadcast=True,
        text="loud reply <@U0000ANA>",
    )
    assert sent["message"]["subtype"] == "thread_broadcast"
    ana = state(ui, "xoxp-ana", "C0000GEN")
    assert ana["unread_count"] == before["unread_count"] + 1
    assert ana["mention_count"] == before["mention_count"] + 1
    assert ana["at_mention_count"] == before["at_mention_count"] + 1
    assert ana["latest"] == sent["ts"]
    call(ui, "xoxp-ana", "conversations.mark", channel="C0000GEN", ts=sent["ts"])
    assert state(ui, "xoxp-ana", "C0000GEN")["unread_count"] == 0
