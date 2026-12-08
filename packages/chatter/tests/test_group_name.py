"""Group display names are private metadata, independent of DM identity."""

import socket
import threading
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import httpx
import pytest
import uvicorn
from sqlmodel import Session, col, create_engine, select

from chatter.models import Channel, Member, Message
from chatter.ui import create_ui_app


@pytest.fixture
def ui(world_url: str) -> Iterator[httpx.Client]:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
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
        with httpx.Client(
            base_url=f"http://127.0.0.1:{sock.getsockname()[1]}"
        ) as client:
            yield client
    finally:
        server.should_exit = True
        thread.join(5)
        sock.close()
        assert not thread.is_alive()


def test_group_name_contract(ui: httpx.Client, world_url: str) -> None:
    def api(token: str, method: str, **body: object) -> dict[str, Any]:
        result: dict[str, Any] = ui.post(
            f"/api/{method}", headers={"Authorization": f"Bearer {token}"}, json=body
        ).json()
        return result

    def name(token: str, channel: str, value: str, **extra: object) -> dict[str, Any]:
        result: dict[str, Any] = ui.post(
            "/ui/group-name",
            headers={"Authorization": f"Bearer {token}"},
            json={"channel": channel, "name": value, **extra},
        ).json()
        return result

    assert (
        ui.post("/ui/group-name", json={"channel": "x", "name": "x"}).status_code == 401
    )
    group = api("xoxp-ana", "conversations.open", users="U0000BEN,U0000CHO")["channel"][
        "id"
    ]
    im = api("xoxp-ana", "conversations.open", users="U0000BEN")["channel"]["id"]
    api("xoxp-ana", "chat.postMessage", channel=group, text="before name")
    engine = create_engine(world_url)
    with Session(engine) as session:
        before = session.get(Channel, group)
        assert before is not None
        key = before.dm_key
        members = session.exec(
            select(Member.user_id).where(Member.channel_id == group)
        ).all()
        history = session.exec(
            select(Message.ts).where(Message.channel_id == group)
        ).all()
    assert name("xoxp-dia", group, "secret")["error"] == "channel_not_found"
    assert name("xoxp-ana", im, "wrong type")["error"] == "invalid_channel_type"
    for bad in ("a" * 81, "bad\nname", "bad\x00name"):
        assert name("xoxp-ana", group, bad)["error"] == "invalid_name"
    assert (
        name("xoxp-ana", group, " First group ", only_if_empty=True)["name"]
        == "First group"
    )
    assert (
        name("xoxp-ben", group, "Ignored", only_if_empty=True)["error"]
        == "name_already_set"
    )
    assert name("xoxp-ben", group, "Wrong", expected_name="")["error"] == "name_changed"
    assert name("xoxp-ben", group, "Renamed group", expected_name="First group")["ok"]
    assert (
        name("xoxp-ana", group, "Stale", expected_name="First group")["error"]
        == "name_changed"
    )
    assert (
        api("xoxp-cho", "conversations.info", channel=group)["channel"][
            "group_display_name"
        ]
        == "Renamed group"
    )
    assert (
        api("xoxp-dia", "conversations.info", channel=group)["error"]
        == "channel_not_found"
    )
    assert group not in {
        item["id"]
        for item in api("xoxp-dia", "conversations.list", types="mpim")["channels"]
    }
    assert (
        api("xoxp-ben", "conversations.open", users="U0000CHO,U0000ANA")["channel"][
            "id"
        ]
        == group
    )
    with Session(engine) as session:
        row = session.get(Channel, group)
        assert (
            row is not None
            and row.dm_key == key
            and row.group_display_name == "Renamed group"
        )
        assert (
            session.exec(select(Member.user_id).where(Member.channel_id == group)).all()
            == members
        )
        events = session.exec(
            select(Message).where(Message.channel_id == group).order_by(col(Message.ts))
        ).all()
        assert [row.ts for row in events[:1]] == history
        assert [
            (row.subtype, row.old_value, row.new_value, row.user_id)
            for row in events[1:]
        ] == [
            ("group_name", "", "First group", "U0000ANA"),
            ("group_name", "First group", "Renamed group", "U0000BEN"),
        ]
        assert (
            len(session.exec(select(Channel).where(Channel.dm_key == key)).all()) == 1
        )
    engine.dispose()


def test_group_events_and_atomic_send(ui: httpx.Client, world_url: str) -> None:
    def call(path: str, token: str = "xoxp-ana", **body: object) -> dict[str, Any]:
        result: dict[str, Any] = ui.post(
            path, headers={"Authorization": f"Bearer {token}"}, json=body
        ).json()
        return result

    group = call("/api/conversations.open", users="U0000BEN,U0000CHO")["channel"]["id"]
    im = call("/api/conversations.open", users="U0000BEN")["channel"]["id"]
    assert (
        call("/api/conversations.setTopic", channel=im, topic="no")["error"]
        == "method_not_supported_for_channel_type"
    )
    assert (
        call("/api/conversations.setPurpose", channel=group, purpose="no")["error"]
        == "method_not_supported_for_channel_type"
    )
    assert (
        call("/api/conversations.setTopic", channel=group, topic="x" * 251)["error"]
        == "too_long"
    )
    send = {"channel": group, "text": "hello", "name": "Team", "expected_name": ""}
    assert ui.post("/ui/group-send", json=send).status_code == 401
    assert call("/ui/group-send", "xoxp-dia", **send)["error"] == "channel_not_found"
    assert call("/ui/group-send", **{**send, "text": ""})["error"] == "no_text"
    sent = call("/ui/group-send", **send)
    assert sent["ok"] and sent["message"]["text"] == "hello"
    assert call("/ui/group-send", **send)["error"] == "name_changed"
    assert call("/ui/group-name", channel=group, name="Team", expected_name="Team")[
        "ok"
    ]
    assert (
        call("/ui/group-name", channel=group, name="", expected_name="wrong")["error"]
        == "name_changed"
    )
    assert call(
        "/ui/group-name", "xoxp-ben", channel=group, name="", expected_name="Team"
    )["ok"]
    assert (
        call("/api/conversations.setTopic", "xoxp-dia", channel=group, topic="secret")[
            "error"
        ]
        == "channel_not_found"
    )
    assert call(
        "/api/conversations.setTopic", "xoxp-ben", channel=group, topic="Planning"
    )["ok"]
    assert call("/api/conversations.setTopic", channel=group, topic="Planning")["ok"]
    assert call("/api/conversations.setTopic", channel=group, topic="")["ok"]
    info = call("/api/conversations.info", channel=group)["channel"]
    assert info["group_display_name"] == "" and info["topic"]["value"] == ""
    listed = call("/api/conversations.list", types="mpim")["channels"]
    assert listed[0]["topic"]["value"] == ""
    messages = call("/api/conversations.history", channel=group)["messages"]
    assert [m.get("subtype") for m in reversed(messages)] == [
        None,
        "group_name",
        "group_name",
        "group_topic",
        "group_topic",
    ]
    assert messages[-2]["old_name"] == "" and messages[-2]["name"] == "Team"
    assert (
        messages[-3]["old_name"] == "Team"
        and messages[-3]["name"] == ""
        and messages[-3]["user"] == "U0000BEN"
    )
    assert messages[1]["topic"] == "Planning" and messages[0]["topic"] == ""
    event_ts = messages[-2]["ts"]
    for path, args in [
        ("chat.update", {"ts": event_ts, "text": "forged"}),
        ("chat.delete", {"ts": event_ts}),
        ("reactions.add", {"timestamp": event_ts, "name": "wave"}),
        ("reactions.remove", {"timestamp": event_ts, "name": "wave"}),
        ("chat.postMessage", {"thread_ts": event_ts, "text": "reply"}),
        ("conversations.replies", {"ts": event_ts}),
    ]:
        assert not call("/api/" + path, channel=group, **args)["ok"]
    assert (
        call("/api/conversations.history", "xoxp-dia", channel=group)["error"]
        == "channel_not_found"
    )
    engine = create_engine(world_url)
    try:
        with Session(engine) as session:
            rows = session.exec(
                select(Message)
                .where(Message.channel_id == group)
                .order_by(col(Message.ts))
            ).all()
            assert len(rows) == 5 and rows[0].text == "hello"
            assert [row.user_id for row in rows] == [
                "U0000ANA",
                "U0000ANA",
                "U0000BEN",
                "U0000BEN",
                "U0000ANA",
            ]
            assert rows[0].ts < rows[1].ts
            channel = session.get(Channel, group)
            assert channel is not None
            channel.is_archived = True
            session.add(channel)
            session.commit()
        assert (
            call("/ui/group-name", channel=group, name="new", expected_name="")["error"]
            == "is_archived"
        )
        assert (
            call(
                "/ui/group-send",
                channel=group,
                text="new",
                name="new",
                expected_name="",
            )["error"]
            == "is_archived"
        )
        assert (
            call("/api/conversations.setTopic", channel=group, topic="new")["error"]
            == "is_archived"
        )
        with Session(engine) as session:
            assert (
                len(
                    session.exec(
                        select(Message).where(Message.channel_id == group)
                    ).all()
                )
                == 5
            )
    finally:
        engine.dispose()


def test_group_send_conflict_is_atomic_under_concurrency(
    ui: httpx.Client, world_url: str
) -> None:
    group = ui.post(
        "/api/conversations.open",
        headers={"Authorization": "Bearer xoxp-ana"},
        json={"users": "U0000BEN,U0000CHO"},
    ).json()["channel"]["id"]
    barrier = threading.Barrier(2)

    def send(value: str) -> dict[str, Any]:
        barrier.wait()
        result: dict[str, Any] = ui.post(
            "/ui/group-send",
            headers={"Authorization": "Bearer xoxp-ana"},
            json={"channel": group, "text": value, "name": value, "expected_name": ""},
        ).json()
        return result

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(send, ["Alpha", "Beta"]))
    assert sum(result["ok"] for result in results) == 1
    assert [result["error"] for result in results if not result["ok"]] == [
        "name_changed"
    ]
    engine = create_engine(world_url)
    try:
        with Session(engine) as session:
            rows = session.exec(
                select(Message)
                .where(Message.channel_id == group)
                .order_by(col(Message.ts))
            ).all()
            channel = session.get(Channel, group)
            assert channel is not None and len(rows) == 2
            assert rows[0].subtype is None and rows[1].subtype == "group_name"
            assert rows[0].text == rows[1].new_value == channel.group_display_name
    finally:
        engine.dispose()


def test_group_name_compare_and_set_serializes_concurrent_writers(
    ui: httpx.Client, world_url: str
) -> None:
    group = ui.post(
        "/api/conversations.open",
        headers={"Authorization": "Bearer xoxp-ana"},
        json={"users": "U0000BEN,U0000CHO"},
    ).json()["channel"]["id"]
    barrier = threading.Barrier(2)

    def rename(value: str) -> dict[str, Any]:
        barrier.wait()
        result: dict[str, Any] = ui.post(
            "/ui/group-name",
            headers={"Authorization": "Bearer xoxp-ana"},
            json={"channel": group, "name": value, "expected_name": ""},
        ).json()
        return result

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(rename, ["Alpha", "Beta"]))
    assert sum(result["ok"] for result in results) == 1
    assert [result["error"] for result in results if not result["ok"]] == [
        "name_changed"
    ]
    winner = next(result["name"] for result in results if result["ok"])
    engine = create_engine(world_url)
    with Session(engine) as session:
        channel = session.get(Channel, group)
        assert channel is not None and channel.group_display_name == winner
    engine.dispose()
