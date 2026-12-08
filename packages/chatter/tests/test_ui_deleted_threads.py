"""Deleted-parent display contracts over a real socket and independent SQL."""

import socket
import threading
import time
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
import uvicorn
from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError
from slack_sdk.web.slack_response import SlackResponse
from sqlmodel import Session, create_engine, select

from chatter.models import Message, Reaction
from chatter.ui import create_ui_app
from chatter.wire import ts_key


def payload(response: SlackResponse) -> dict[str, Any]:
    assert isinstance(response.data, dict)
    return response.data


@pytest.fixture
def ui_url(world_url: str) -> Iterator[str]:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    url = f"http://127.0.0.1:{sock.getsockname()[1]}"
    server = uvicorn.Server(
        uvicorn.Config(create_ui_app(world_url), log_level="warning", ws="none")
    )
    thread = threading.Thread(
        target=server.run, kwargs={"sockets": [sock]}, daemon=True
    )
    thread.start()
    try:
        deadline = time.monotonic() + 5
        while not server.started:
            if not thread.is_alive() or time.monotonic() >= deadline:
                pytest.fail("Uvicorn did not start")
            time.sleep(0.01)
        yield url
    finally:
        server.should_exit = True
        thread.join(5)
        sock.close()
        assert not thread.is_alive()


def test_post_to_deleted_root(ui_url: str, world_url: str) -> None:
    channel = "C0000LDS"
    sdk = WebClient(token="xoxp-ana", base_url=f"{ui_url}/api/", retry_handlers=[])
    outsider = WebClient(token="xoxp-ben", base_url=f"{ui_url}/api/", retry_handlers=[])
    parent = payload(sdk.chat_postMessage(channel=channel, text="deleted secret"))["ts"]
    first = payload(
        sdk.chat_postMessage(channel=channel, text="first reply", thread_ts=parent)
    )["ts"]
    sdk.chat_delete(channel=channel, ts=parent)
    posted = payload(
        sdk.chat_postMessage(channel=channel, text="after deletion", thread_ts=parent)
    )
    assert posted["message"]["thread_ts"] == parent
    second = posted["ts"]
    assert ts_key(second) > ts_key(first) > ts_key(parent)
    through_reply = payload(
        sdk.chat_postMessage(channel=channel, text="through reply", thread_ts=first)
    )["ts"]
    assert ts_key(through_reply) > ts_key(second)
    with pytest.raises(SlackApiError) as denied:
        outsider.chat_postMessage(
            channel=channel, text="unauthorized", thread_ts=parent
        )
    assert denied.value.response["error"] == "channel_not_found"
    sdk.chat_delete(channel=channel, ts=first)
    with pytest.raises(SlackApiError) as deleted_target:
        sdk.chat_postMessage(channel=channel, text="invalid", thread_ts=first)
    assert deleted_target.value.response["error"] == "invalid_arguments"
    with pytest.raises(SlackApiError) as missing_target:
        sdk.chat_postMessage(channel=channel, text="invalid", thread_ts="1.000000")
    assert missing_target.value.response["error"] == "invalid_arguments"
    with httpx.Client(
        base_url=ui_url,
        trust_env=False,
        timeout=5,
        headers={"Authorization": "Bearer xoxp-ana"},
    ) as http:
        placeholder = {
            "ts": parent,
            "thread_ts": parent,
            "deleted": True,
            "reply_count": 2,
        }
        assert (
            placeholder
            in http.get("/ui/history", params={"channel": channel}).json()["messages"]
        )
        first_page = http.get(
            "/ui/replies", params={"channel": channel, "ts": parent, "limit": 1}
        ).json()
        assert first_page["messages"] == [placeholder]
        second_page = http.get(
            "/ui/replies",
            params={
                "channel": channel,
                "ts": parent,
                "limit": 1,
                "cursor": first_page["response_metadata"]["next_cursor"],
            },
        ).json()
        assert second_page["messages"][0]["ts"] == second
        third_page = http.get(
            "/ui/replies",
            params={
                "channel": channel,
                "ts": parent,
                "limit": 1,
                "cursor": second_page["response_metadata"]["next_cursor"],
            },
        ).json()
        assert third_page["messages"][0]["ts"] == through_reply
        assert "deleted secret" not in str(first_page)
        sdk.chat_delete(channel=channel, ts=second)
        sdk.chat_delete(channel=channel, ts=through_reply)
        assert parent not in [
            m["ts"]
            for m in http.get("/ui/history", params={"channel": channel}).json()[
                "messages"
            ]
        ]
        fresh = payload(
            sdk.chat_postMessage(
                channel=channel, text="revived thread", thread_ts=parent
            )
        )["ts"]
        assert ts_key(fresh) > ts_key(through_reply)
        history = http.get("/ui/history", params={"channel": channel}).json()
        assert {**placeholder, "reply_count": 1} in history["messages"]
        thread = http.get(
            "/ui/replies", params={"channel": channel, "ts": parent}
        ).json()
        assert thread["messages"][0] == {**placeholder, "reply_count": 1}
        assert thread["messages"][1]["text"] == "revived thread"
        assert "deleted secret" not in str(thread)
    engine = create_engine(world_url)
    try:
        with Session(engine) as session:
            root = session.get(Message, (channel, int(parent.replace(".", ""))))
            new = session.get(Message, (channel, int(fresh.replace(".", ""))))
            assert root and root.deleted and root.text == "" and root.edited_ts is None
            assert (
                new
                and not new.deleted
                and new.thread_ts == root.ts
                and new.text == "revived thread"
            )
    finally:
        engine.dispose()
    sdk.conversations_archive(channel=channel)
    with pytest.raises(SlackApiError) as archived:
        sdk.chat_postMessage(channel=channel, text="blocked", thread_ts=parent)
    assert archived.value.response["error"] == "is_archived"


def test_deleted_root_discovery_and_thread(ui_url: str, world_url: str) -> None:
    channel = "C0000LDS"
    sdk = WebClient(token="xoxp-ana", base_url=f"{ui_url}/api/", retry_handlers=[])
    parent = payload(sdk.chat_postMessage(channel=channel, text="secret deleted root"))[
        "ts"
    ]
    replies = [
        payload(
            sdk.chat_postMessage(
                channel=channel, text=f"retained {i}", thread_ts=parent
            )
        )["ts"]
        for i in range(3)
    ]
    sdk.reactions_add(channel=channel, timestamp=parent, name="eyes")
    sdk.chat_delete(channel=channel, ts=parent)
    engine = create_engine(world_url)
    try:
        with Session(engine) as session:
            root = session.get(Message, (channel, int(parent.replace(".", ""))))
            assert root and root.deleted and root.text == ""
            assert not session.exec(
                select(Reaction).where(
                    Reaction.channel_id == channel, Reaction.message_ts == root.ts
                )
            ).all()
            children = [
                session.get(Message, (channel, int(ts.replace(".", ""))))
                for ts in replies
            ]
            assert [m.text for m in children if m] == [
                "retained 0",
                "retained 1",
                "retained 2",
            ]
            assert all(m and m.thread_ts == root.ts and not m.deleted for m in children)
            # Even inconsistent old reaction rows must never enter the placeholder.
            session.add(
                Reaction(
                    channel_id=channel,
                    message_ts=root.ts,
                    name="eyes",
                    user_id="U0000ANA",
                )
            )
            session.commit()
        with httpx.Client(base_url=ui_url, trust_env=False, timeout=5) as http:
            auth = {"Authorization": "Bearer xoxp-ana"}

            def get(path: str, **params: Any) -> dict[str, Any]:
                response = http.get(path, params=params, headers=auth)
                assert response.status_code == 200
                body: dict[str, Any] = response.json()
                return body

            assert (
                http.get("/ui/history", params={"channel": channel}).status_code == 401
            )
            for path in ("/ui/history", "/ui/replies"):
                denied = http.get(
                    path,
                    params={"channel": channel, "ts": parent},
                    headers={"Authorization": "Bearer xoxp-ben"},
                )
                assert denied.json() == {"ok": False, "error": "channel_not_found"}
                public_denied = http.get(
                    path,
                    params={"channel": "C0000ENG", "ts": parent},
                    headers={"Authorization": "Bearer xoxp-cho"},
                )
                # Public history is readable without joining (Slack preview).
                assert public_denied.json().get("ok") is True or (
                    public_denied.json()["error"] == "thread_not_found"
                )
            placeholder = {
                "ts": parent,
                "thread_ts": parent,
                "deleted": True,
                "reply_count": 3,
            }
            history = get("/ui/history", channel=channel)
            assert placeholder in history["messages"]
            assert "secret deleted root" not in str(history)
            assert parent not in [
                row["ts"]
                for row in payload(sdk.conversations_history(channel=channel))[
                    "messages"
                ]
            ]
            page = get("/ui/replies", channel=channel, ts=parent, limit=1)
            assert page["messages"] == [placeholder] and page["has_more"]
            found = []
            while page["response_metadata"]["next_cursor"]:
                page = get(
                    "/ui/replies",
                    channel=channel,
                    ts=parent,
                    limit=1,
                    cursor=page["response_metadata"]["next_cursor"],
                )
                found.extend(page["messages"])
            assert [m["text"] for m in found] == [
                "retained 0",
                "retained 1",
                "retained 2",
            ]
            assert (
                get("/ui/replies", channel=channel, ts=replies[0])["messages"][0]
                == placeholder
            )
            assert (
                get("/api/conversations.replies", channel=channel, ts=parent)["error"]
                == "thread_not_found"
            )
            assert (
                http.post(
                    "/api/chat.delete",
                    headers=auth,
                    json={"channel": channel, "ts": parent},
                ).json()["error"]
                == "message_not_found"
            )
            sdk.chat_delete(channel=channel, ts=replies[1])
            after = get("/ui/replies", channel=channel, ts=parent)
            assert after["messages"][0] == {**placeholder, "reply_count": 2}
            assert [m["ts"] for m in after["messages"][1:]] == [replies[0], replies[2]]
            assert (
                get("/ui/history", channel=channel)["messages"][0]["reply_count"] == 2
            )
            with Session(engine) as session:
                deleted_reply = session.get(
                    Message, (channel, int(replies[1].replace(".", "")))
                )
                remaining_reply = session.get(
                    Message, (channel, int(replies[2].replace(".", "")))
                )
                assert (
                    deleted_reply and deleted_reply.deleted and deleted_reply.text == ""
                )
                assert (
                    remaining_reply
                    and not remaining_reply.deleted
                    and remaining_reply.text == "retained 2"
                )
            sdk.chat_delete(channel=channel, ts=replies[0])
            sdk.chat_delete(channel=channel, ts=replies[2])
            assert parent not in [
                m["ts"] for m in get("/ui/history", channel=channel)["messages"]
            ]
            assert get("/ui/replies", channel=channel, ts=parent)["messages"] == [
                {**placeholder, "reply_count": 0}
            ]
    finally:
        engine.dispose()
