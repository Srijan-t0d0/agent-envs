"""Text message lifecycle over the API and persisted SQL state."""

from typing import Any

from fastapi.testclient import TestClient
from sqlmodel import Session, create_engine, select

from chatter.models import Message, Reaction
from chatter.wire import ts_key


def call(
    client: TestClient, method: str, token: str = "xoxp-ana", **args: Any
) -> dict[str, Any]:
    response = client.post(
        f"/api/{method}", headers={"Authorization": f"Bearer {token}"}, json=args
    )
    assert response.status_code == 200
    body: dict[str, Any] = response.json()
    return body


def test_update_delete_and_preserved_thread(client: TestClient, world_url: str) -> None:
    channel = "C0000GEN"
    parent = call(client, "chat.postMessage", channel=channel, text="parent")["ts"]
    reply = call(
        client, "chat.postMessage", channel=channel, thread_ts=parent, text="reply"
    )["ts"]
    assert call(
        client, "reactions.add", channel=channel, timestamp=parent, name="eyes"
    )["ok"]
    assert (
        call(client, "chat.update", "xoxp-ben", channel=channel, ts=parent, text="no")[
            "error"
        ]
        == "cant_update_message"
    )
    assert (
        call(client, "chat.delete", "xoxp-ben", channel=channel, ts=parent)["error"]
        == "cant_delete_message"
    )
    updated = call(client, "chat.update", channel=channel, ts=parent, text="changed")
    assert updated["text"] == "changed" and updated["ts"] == parent
    assert ts_key(updated["message"]["edited"]["ts"]) > ts_key(parent)
    assert call(client, "chat.delete", channel=channel, ts=parent) == {
        "ok": True,
        "channel": channel,
        "ts": parent,
    }
    assert (
        call(client, "chat.update", channel=channel, ts=parent, text="no")["error"]
        == "message_not_found"
    )
    assert (
        call(client, "reactions.add", channel=channel, timestamp=parent, name="eyes")[
            "error"
        ]
        == "message_not_found"
    )
    assert (
        call(client, "conversations.replies", channel=channel, ts=reply)["error"]
        == "thread_not_found"
    )
    assert parent not in [
        m["ts"]
        for m in call(client, "conversations.history", channel=channel)["messages"]
    ]
    engine = create_engine(world_url)
    try:
        with Session(engine) as session:
            p = session.get(Message, (channel, int(parent.replace(".", ""))))
            r = session.get(Message, (channel, int(reply.replace(".", ""))))
            assert p and p.deleted and p.text == "" and p.edited_ts is None
            assert r and not r.deleted and r.text == "reply" and r.thread_ts == p.ts
            assert not session.exec(
                select(Reaction).where(
                    Reaction.channel_id == channel, Reaction.message_ts == p.ts
                )
            ).all()
    finally:
        engine.dispose()


def test_reply_delete_and_access(client: TestClient) -> None:
    channel = "C0000GEN"
    parent = call(client, "chat.postMessage", channel=channel, text="parent")["ts"]
    reply = call(
        client, "chat.postMessage", channel=channel, thread_ts=parent, text="reply"
    )["ts"]
    assert call(client, "chat.delete", channel=channel, ts=reply)["ok"]
    rows = call(client, "conversations.replies", channel=channel, ts=parent)["messages"]
    assert len(rows) == 1 and "reply_count" not in rows[0]
    assert (
        call(
            client, "chat.update", "xoxp-ben", channel="C0000LDS", ts=parent, text="no"
        )["error"]
        == "channel_not_found"
    )
    assert (
        call(client, "chat.delete", "xoxp-cho", channel="C0000ENG", ts=parent)["error"]
        == "no_permission"
    )
    assert (
        client.post("/api/chat.delete", json={"channel": channel, "ts": parent}).json()[
            "error"
        ]
        == "not_authed"
    )
