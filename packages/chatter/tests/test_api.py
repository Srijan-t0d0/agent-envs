"""HTTP contract tests, including an unchanged Slack SDK on a real socket."""

import json
import socket
import threading
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
import uvicorn
from fastapi.testclient import TestClient
from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError
from slack_sdk.web.slack_response import SlackResponse
from sqlmodel import Session, col, create_engine, select
from sqlmodel.ext.asyncio.session import AsyncSession

from chatter.api import METHODS, create_app
from chatter.arguments import require
from chatter.models import Channel, Reaction
from chatter.wire import ApiError
from chatter.world import User


def payload(response: SlackResponse) -> dict[str, Any]:
    assert isinstance(response.data, dict)
    return response.data


ANA = {
    "ok": True,
    "team": "Chatter",
    "team_id": "T0000CHAT",
    "url": "https://chatter.test/",
    "user": "ana",
    "user_id": "U0000ANA",
}


def result(
    client: TestClient,
    method: str = "POST",
    path: str = "/api/auth.test",
    **kwargs: Any,
) -> dict[str, Any]:
    response = client.request(method, path, **kwargs)
    assert response.status_code == 200
    body: dict[str, Any] = response.json()
    return body


@pytest.mark.parametrize("method", ["GET", "POST"])
@pytest.mark.parametrize(
    "kwargs",
    [
        {"headers": {"Authorization": "Bearer xoxp-ana"}},
        {"params": {"token": "xoxp-ana"}},
        {"data": {"token": "xoxp-ana"}},
        {"files": {"token": (None, "xoxp-ana")}},
        {"json": {}, "headers": {"Authorization": "Bearer xoxp-ana"}},
        {"json": {"token": "ignored"}, "params": {"token": "xoxp-ana"}},
        {"headers": {"Authorization": "Basic ignored"}, "data": {"token": "xoxp-ana"}},
        {
            "headers": {"Authorization": "Bearer xoxp-ana"},
            "data": {"token": "bad"},
            "params": {"token": "xoxp-ben"},
        },
        {"data": {"token": "xoxp-ana"}, "params": {"token": "xoxp-ben"}},
        {
            "content": b"",
            "headers": {
                "Content-Type": "application/json; charset=utf-8",
                "Authorization": "Bearer xoxp-ana",
            },
        },
    ],
)
def test_auth_sources(client: TestClient, method: str, kwargs: dict[str, Any]) -> None:
    assert result(client, method, **kwargs) == ANA


@pytest.mark.parametrize(
    ("kwargs", "code"),
    [
        ({}, "not_authed"),
        ({"json": {"token": "xoxp-ana"}}, "not_authed"),
        ({"headers": {"Authorization": "Basic xoxp-ana"}}, "not_authed"),
        ({"params": {"token": "bad"}}, "invalid_auth"),
        ({"data": {"token": "bad"}}, "invalid_auth"),
        (
            {
                "headers": {"Authorization": "Bearer bad"},
                "params": {"token": "xoxp-ana"},
            },
            "invalid_auth",
        ),
        (
            {"headers": {"Authorization": "Bearer "}, "data": {"token": "xoxp-ana"}},
            "invalid_auth",
        ),
        ({"params": {"token": ""}}, "invalid_auth"),
        ({"params": {"token": "\0"}}, "invalid_auth"),
    ],
)
def test_auth_errors(client: TestClient, kwargs: dict[str, Any], code: str) -> None:
    assert result(client, **kwargs) == {"ok": False, "error": code}


def test_authenticated_identity(client: TestClient) -> None:
    assert result(client, params={"token": "xoxp-ben"}) == {
        **ANA,
        "user": "ben",
        "user_id": "U0000BEN",
    }


@pytest.mark.parametrize(
    ("token", "code"),
    [(None, "not_authed"), ("bad", "invalid_auth"), ("xoxp-ana", "invalid_form_data")],
)
def test_malformed_form(client: TestClient, token: str | None, code: str) -> None:
    headers = {"Content-Type": "multipart/form-data"}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    assert result(client, headers=headers, content="missing boundary") == {
        "ok": False,
        "error": code,
    }


@pytest.mark.parametrize("body", [b"{", b"not json", b"\xff"])
@pytest.mark.parametrize(
    ("path", "token", "expected"),
    [
        (
            "/api/unknown",
            None,
            {"ok": False, "error": "unknown_method", "req_method": "unknown"},
        ),
        (
            "/api/unknown",
            "bad",
            {"ok": False, "error": "unknown_method", "req_method": "unknown"},
        ),
        ("/api/auth.test", None, {"ok": False, "error": "not_authed"}),
        ("/api/auth.test", "bad", {"ok": False, "error": "invalid_auth"}),
        ("/api/auth.test", "xoxp-ana", {"ok": False, "error": "invalid_json"}),
    ],
)
def test_error_order(
    client: TestClient,
    body: bytes,
    path: str,
    token: str | None,
    expected: dict[str, Any],
) -> None:
    headers = {"Content-Type": "application/json"}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    assert result(client, path=path, headers=headers, content=body) == expected


@pytest.mark.parametrize("body", [[], [1], None, "text", 5, True])
@pytest.mark.parametrize("token", [None, "bad", "xoxp-ana"])
def test_nonobject_json(client: TestClient, body: Any, token: str | None) -> None:
    headers = {"Content-Type": "application/json"}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    code = (
        "not_authed"
        if token is None
        else "invalid_auth"
        if token == "bad"
        else "json_not_object"
    )
    assert result(client, headers=headers, content=json.dumps(body)) == {
        "ok": False,
        "error": code,
    }


@pytest.mark.parametrize("method", ["GET", "POST"])
@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        ({"params": {"number": 5, "token": "bad"}}, {"number": "5"}),
        ({"data": {"number": 5, "token": "bad"}}, {"number": "5"}),
        (
            {
                "json": {
                    "number": 5,
                    "flag": False,
                    "nothing": None,
                    "items": [1],
                    "object": {"key": "value"},
                    "token": "bad",
                }
            },
            {
                "number": 5,
                "flag": False,
                "nothing": None,
                "items": [1],
                "object": {"key": "value"},
            },
        ),
        (
            {"params": {"number": 1, "keep": "yes"}, "json": {"number": 5}},
            {"number": 5, "keep": "yes"},
        ),
        (
            {"params": {"number": 1, "keep": "yes"}, "data": {"number": 5}},
            {"number": "5", "keep": "yes"},
        ),
        (
            {"files": {"upload": ("test.txt", b"ignored"), "number": (None, "5")}},
            {"number": "5"},
        ),
        ({"headers": {"Content-Type": "text/plain"}, "content": "ignored"}, {}),
    ],
)
def test_late_method_and_arguments(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    kwargs: dict[str, Any],
    expected: dict[str, Any],
    method: str,
) -> None:
    async def echo(
        session: AsyncSession, user: User, args: dict[str, Any]
    ) -> dict[str, Any]:
        return {"user_id": user.id, "args": args}

    monkeypatch.setitem(METHODS, "echo.test", echo)
    kwargs = kwargs.copy()
    headers = {"Authorization": "Bearer xoxp-ana", **kwargs.pop("headers", {})}
    assert result(client, method, path="/api/echo.test", headers=headers, **kwargs) == {
        "ok": True,
        "user_id": "U0000ANA",
        "args": expected,
    }


def test_body_validation_before_handler(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def needs_value(
        session: AsyncSession, user: User, args: dict[str, Any]
    ) -> dict[str, Any]:
        return {"value": require(args, "value")}

    monkeypatch.setitem(METHODS, "require.test", needs_value)
    headers = {"Authorization": "Bearer xoxp-ana", "Content-Type": "application/json"}
    assert result(client, path="/api/require.test", headers=headers, content="{") == {
        "ok": False,
        "error": "invalid_json",
    }
    assert result(client, path="/api/require.test", headers=headers, json={}) == {
        "ok": False,
        "error": "missing_argument",
    }
    assert result(
        client, path="/api/require.test", headers=headers, json={"value": 5}
    ) == {"ok": True, "value": 5}


def test_error_extra_fields(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fail(
        session: AsyncSession, user: User, args: dict[str, Any]
    ) -> dict[str, Any]:
        raise ApiError("custom_error", needed="channel", details={"count": 5})

    monkeypatch.setitem(METHODS, "fail.test", fail)
    assert result(client, path="/api/fail.test", params={"token": "xoxp-ana"}) == {
        "ok": False,
        "error": "custom_error",
        "needed": "channel",
        "details": {"count": 5},
    }


@pytest.mark.parametrize("args", [{}, {"value": None}, {"value": ""}])
def test_require_missing(args: dict[str, Any]) -> None:
    with pytest.raises(ApiError, match="^missing_argument$"):
        require(args, "value")


@pytest.mark.parametrize("value", [0, False, [], {}, "hello", 5])
def test_require_preserves_values(value: Any) -> None:
    assert require({"value": value}, "value") is value


@pytest.fixture
def base_url(world_url: str) -> Iterator[str]:
    sock = socket.socket()
    # Keep the OS-assigned port bound until Uvicorn takes over.
    sock.bind(("127.0.0.1", 0))
    url = f"http://127.0.0.1:{sock.getsockname()[1]}/api/"
    server = uvicorn.Server(
        uvicorn.Config(create_app(world_url), log_level="warning", ws="none")
    )
    thread = threading.Thread(
        target=server.run, kwargs={"sockets": [sock]}, daemon=True
    )
    thread.start()
    try:
        deadline = time.monotonic() + 5
        while not server.started:
            if not thread.is_alive() or time.monotonic() >= deadline:
                pytest.fail("Uvicorn did not start within five seconds")
            time.sleep(0.01)
        yield url
    finally:
        server.should_exit = True
        thread.join(5)
        sock.close()
        assert not thread.is_alive()


def test_sdk_remove_reactions_and_concurrency(base_url: str, world_url: str) -> None:
    client = WebClient(token="xoxp-ana", base_url=base_url, retry_handlers=[])
    channel = "C0000GEN"
    parent = "1793444400.000200"
    reply = "1793444460.000300"
    engine = create_engine(world_url)
    with Session(engine) as session:
        before = [
            r.model_dump()
            for r in session.exec(select(Reaction).order_by(col(Reaction.id))).all()
        ]
    for timestamp in (parent, reply):
        assert payload(
            client.reactions_add(channel=channel, timestamp=timestamp, name="eyes")
        )["ok"]
        messages = payload(client.conversations_replies(channel=channel, ts=parent))[
            "messages"
        ]
        assert any(
            r["name"] == "eyes" and "U0000ANA" in r["users"]
            for m in messages
            if m["ts"] == timestamp
            for r in m.get("reactions", [])
        )
        assert payload(
            client.reactions_remove(channel=channel, timestamp=timestamp, name="eyes")
        )["ok"]
        messages = payload(client.conversations_replies(channel=channel, ts=parent))[
            "messages"
        ]
        assert all(
            "U0000ANA" not in r["users"]
            for m in messages
            if m["ts"] == timestamp
            for r in m.get("reactions", [])
            if r["name"] == "eyes"
        )
    with Session(engine) as session:
        assert [
            r.model_dump()
            for r in session.exec(select(Reaction).order_by(col(Reaction.id))).all()
        ] == before
    engine.dispose()
    assert payload(client.reactions_add(channel=channel, timestamp=reply, name="eyes"))[
        "ok"
    ]
    barrier = threading.Barrier(2)

    def remove() -> str:
        worker = WebClient(token="xoxp-ana", base_url=base_url, retry_handlers=[])
        barrier.wait(timeout=10)
        try:
            worker.reactions_remove(channel=channel, timestamp=reply, name="eyes")
            return "ok"
        except SlackApiError as exc:
            return str(exc.response["error"])

    with ThreadPoolExecutor(max_workers=2) as executor:
        assert sorted(executor.map(lambda _: remove(), range(2))) == [
            "no_reaction",
            "ok",
        ]


def test_sdk_dm_concurrent_open(base_url: str, world_url: str) -> None:
    barrier = threading.Barrier(2)

    def open_dm(token: str, users: str) -> str:
        client = WebClient(token=token, base_url=base_url, retry_handlers=[])
        barrier.wait(timeout=10)
        channel_id = payload(client.conversations_open(users=users))["channel"]["id"]
        assert isinstance(channel_id, str)
        return channel_id

    with ThreadPoolExecutor(max_workers=2) as pool:
        a = pool.submit(open_dm, "xoxp-ana", "U0000BEN,U0000CHO")
        b = pool.submit(open_dm, "xoxp-ben", "U0000CHO,U0000ANA")
        channel = a.result()
        assert b.result() == channel
    client = WebClient(token="xoxp-ana", base_url=base_url, retry_handlers=[])
    full = payload(client.conversations_open(channel=channel, return_im=True))[
        "channel"
    ]
    assert full == payload(client.conversations_info(channel=channel))["channel"]
    assert payload(client.conversations_open(channel=channel))["channel"] == {
        "id": channel
    }
    posted = payload(client.chat_postMessage(channel=channel, text="SDK group DM"))
    assert (
        payload(client.conversations_history(channel=channel))["messages"][0]["ts"]
        == posted["ts"]
    )
    with Session(create_engine(world_url)) as session:
        assert (
            len(
                session.exec(
                    select(Channel).where(
                        Channel.dm_key == "U0000ANA,U0000BEN,U0000CHO"
                    )
                ).all()
            )
            == 1
        )
        row = session.get(Channel, channel)
        assert row is not None
        assert (full["created"], full["creator"], full["is_private"]) == (
            row.created,
            row.creator,
            row.is_private,
        )


def test_sdk_conversation_info_and_members(base_url: str, world_url: str) -> None:
    from chatter.models import Member

    client = WebClient(token="xoxp-ana", base_url=base_url, retry_handlers=[])
    engine = create_engine(world_url)
    try:
        with Session(engine) as session:
            expected = list(
                session.exec(
                    select(Member.user_id)
                    .where(Member.channel_id == "C0000GEN")
                    .order_by(Member.user_id)
                ).all()
            )
        info = payload(
            client.conversations_info(channel="C0000GEN", include_num_members=True)
        )
        assert info["channel"]["num_members"] == len(expected)
        members = []
        cursor = ""
        while True:
            page = payload(
                client.conversations_members(channel="C0000GEN", limit=1, cursor=cursor)
            )
            members.extend(page["members"])
            cursor = page["response_metadata"]["next_cursor"]
            if not cursor:
                break
        assert members == expected
        dm = payload(client.conversations_open(users="U0000BEN"))["channel"]["id"]
        assert set(payload(client.conversations_members(channel=dm))["members"]) == {
            "U0000ANA",
            "U0000BEN",
        }
        outsider = WebClient(token="xoxp-cho", base_url=base_url, retry_handlers=[])
        for method in (outsider.conversations_info, outsider.conversations_members):
            with pytest.raises(SlackApiError) as caught:
                method(channel=dm)
            assert caught.value.response["error"] == "channel_not_found"
        other = WebClient(token="xoxp-ben", base_url=base_url, retry_handlers=[])
        for method in (other.conversations_info, other.conversations_members):
            with pytest.raises(SlackApiError) as caught:
                method(channel="C0000LDS")
            assert caught.value.response["error"] == "channel_not_found"
    finally:
        engine.dispose()


def test_sdk_channel_management_and_concurrent_create(
    base_url: str, world_url: str
) -> None:
    barrier = threading.Barrier(2)

    def create(_: int) -> str:
        sdk = WebClient(token="xoxp-ana", base_url=base_url, retry_handlers=[])
        barrier.wait(timeout=10)
        try:
            return str(
                payload(sdk.conversations_create(name="sdk-channel"))["channel"]["id"]
            )
        except SlackApiError as exc:
            return str(exc.response["error"])

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(create, range(2)))
    assert results.count("name_taken") == 1
    channel = next(value for value in results if value != "name_taken")
    sdk = WebClient(token="xoxp-ana", base_url=base_url, retry_handlers=[])
    with pytest.raises(SlackApiError) as caught:
        sdk.conversations_invite(channel=channel, users="U0000BEN,missing,U0000ANA")
    assert caught.value.response["errors"] == [
        {"user": "missing", "ok": False, "error": "user_not_found"},
        {"user": "U0000ANA", "ok": False, "error": "cant_invite_self"},
    ]
    engine = create_engine(world_url)
    try:
        with Session(engine) as session:
            from chatter.models import Member

            assert session.get(Member, (channel, "U0000BEN")) is None
    finally:
        engine.dispose()
    barrier = threading.Barrier(2)

    def invite(_: int) -> str:
        worker = WebClient(token="xoxp-ana", base_url=base_url, retry_handlers=[])
        barrier.wait(timeout=10)
        try:
            worker.conversations_invite(channel=channel, users="U0000BEN")
            return "ok"
        except SlackApiError as exc:
            return str(exc.response["error"])

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(invite, range(2))) == ["already_in_channel", "ok"]
    assert payload(sdk.conversations_setTopic(channel=channel, topic="Topic"))["ok"]
    assert payload(sdk.conversations_setPurpose(channel=channel, purpose="Purpose"))[
        "ok"
    ]
    assert payload(sdk.conversations_rename(channel=channel, name="sdk-renamed"))["ok"]
    assert payload(sdk.conversations_archive(channel=channel))["ok"]
    assert payload(sdk.conversations_unarchive(channel=channel))["ok"]
    ben = WebClient(token="xoxp-ben", base_url=base_url, retry_handlers=[])
    assert payload(ben.conversations_leave(channel=channel))["ok"]
    assert payload(ben.conversations_join(channel=channel))["ok"]
    engine = create_engine(world_url)
    try:
        with Session(engine) as session:
            rows = session.exec(
                select(Channel).where(Channel.name == "sdk-renamed")
            ).all()
            assert len(rows) == 1 and rows[0].id == channel
            assert rows[0].topic == "Topic" and rows[0].purpose == "Purpose"
    finally:
        engine.dispose()


def test_sdk_users(base_url: str, world_url: str) -> None:
    engine = create_engine(world_url)
    try:
        with Session(engine) as session:
            from chatter.models import User

            target = session.get(User, "U0000ANA")
            assert target is not None
            target.display_name = "SDK Display"
            target.title = "SDK Title"
            session.add(target)
            session.commit()
        client = WebClient(token="xoxp-ana", base_url=base_url, retry_handlers=[])
        profile = payload(client.users_info(user="U0000ANA"))["user"]["profile"]
        assert (profile["display_name"], profile["title"]) == (
            "SDK Display",
            "SDK Title",
        )
    finally:
        engine.dispose()
    client = WebClient(token="xoxp-ana", base_url=base_url, retry_handlers=[])
    first = payload(client.users_list(limit=1))
    assert first["ok"] and len(first["members"]) == 1
    next_page = payload(
        client.users_list(limit=1, cursor=first["response_metadata"]["next_cursor"])
    )
    assert next_page["members"][0]["id"] != first["members"][0]["id"]
    user = first["members"][0]
    assert payload(client.users_info(user=user["id"]))["user"] == user
    assert "locale" not in user
    assert (
        payload(client.users_info(user=user["id"], include_locale=True))["user"][
            "locale"
        ]
        == "en-US"
    )
    assert (
        payload(client.users_list(include_locale=True))["members"][0]["locale"]
        == "en-US"
    )
    assert (
        "locale"
        not in payload(client.conversations_info(channel="C0000GEN"))["channel"]
    )
    assert (
        payload(client.conversations_info(channel="C0000GEN", include_locale=True))[
            "channel"
        ]["locale"]
        == "en-US"
    )
    with pytest.raises(SlackApiError) as caught:
        client.users_info(user="U_NOT_FOUND")
    assert caught.value.response["error"] == "user_not_found"


def test_slack_sdk(base_url: str) -> None:
    client = WebClient(token="xoxp-ana", base_url=base_url)
    response = client.auth_test()
    assert response.status_code == 200
    assert response.data == ANA
    with pytest.raises(SlackApiError) as caught:
        WebClient(token="bad", base_url=base_url).auth_test()
    assert caught.value.response.status_code == 200
    assert caught.value.response["error"] == "invalid_auth"


def test_sdk_iterators(base_url: str) -> None:
    client = WebClient(token="xoxp-ana", base_url=base_url)
    # SlackResponse mutates itself on each iteration; snapshot each page now.
    channel_pages = [
        dict(payload(page))
        for page in client.conversations_list(
            limit=1, types="public_channel,private_channel"
        )
    ]
    assert len(channel_pages) == 5
    assert [
        channel["id"] for page in channel_pages for channel in page["channels"]
    ] == ["C0000ENG", "C0000GEN", "C0000LDS", "C0000OLD", "C0000RND"]
    history_pages = [
        dict(payload(page))
        for page in client.conversations_history(channel="C0000GEN", limit=1)
    ]
    assert len(history_pages) == 3
    assert [
        message["ts"] for page in history_pages for message in page["messages"]
    ] == ["1793446200.000500", "1793444400.000200", "1793440800.000100"]
    for page in [channel_pages[-1], history_pages[-1]]:
        assert page["response_metadata"]["next_cursor"] == ""


def test_sdk_text_update_delete(base_url: str, world_url: str) -> None:
    sdk = WebClient(token="xoxp-ana", base_url=base_url, retry_handlers=[])
    other = WebClient(token="xoxp-ben", base_url=base_url, retry_handlers=[])
    channel = "C0000GEN"
    ts = payload(sdk.chat_postMessage(channel=channel, text="SDK original"))["ts"]
    reply = payload(
        sdk.chat_postMessage(channel=channel, text="SDK reply", thread_ts=ts)
    )["ts"]
    with pytest.raises(SlackApiError) as rejected:
        other.chat_delete(channel=channel, ts=ts)
    assert rejected.value.response["error"] == "cant_delete_message"
    assert (
        payload(sdk.chat_update(channel=channel, ts=ts, text="SDK changed"))["message"][
            "edited"
        ]["user"]
        == "U0000ANA"
    )
    assert payload(sdk.chat_delete(channel=channel, ts=ts))["ts"] == ts
    engine = create_engine(world_url)
    try:
        with Session(engine) as session:
            from chatter.models import Message

            parent = session.get(Message, (channel, int(ts.replace(".", ""))))
            child = session.get(Message, (channel, int(reply.replace(".", ""))))
            assert parent is not None and parent.deleted and not parent.text
            assert child is not None and child.text == "SDK reply" and not child.deleted
    finally:
        engine.dispose()


def test_sdk_thread_and_reaction_methods(base_url: str) -> None:
    client = WebClient(token="xoxp-ana", base_url=base_url)
    parent = payload(client.chat_postMessage(channel="C0000GEN", text="New thread"))
    assert parent["ok"] is True
    replies = [
        payload(
            client.chat_postMessage(
                channel="C0000GEN", text=f"Reply {index}", thread_ts=parent["ts"]
            )
        )
        for index in range(3)
    ]
    assert all(reply["message"]["thread_ts"] == parent["ts"] for reply in replies)
    assert client.reactions_add(
        channel="C0000GEN", timestamp=replies[0]["ts"], name="eyes"
    ).data == {"ok": True}
    pages = [
        dict(payload(page))
        for page in client.conversations_replies(
            channel="C0000GEN", ts=parent["ts"], limit=2
        )
    ]
    assert [len(page["messages"]) for page in pages] == [2, 2]
    messages = [message for page in pages for message in page["messages"]]
    assert [message["ts"] for message in messages] == [
        parent["ts"],
        *(reply["ts"] for reply in replies),
    ]
    assert all(message["thread_ts"] == parent["ts"] for message in messages)
    assert messages[0]["reply_count"] == 3
    assert messages[1]["reactions"] == [
        {"name": "eyes", "users": ["U0000ANA"], "count": 1}
    ]
    assert pages[0]["has_more"] is True
    assert pages[0]["response_metadata"]["next_cursor"]
    assert pages[-1]["has_more"] is False
    assert pages[-1]["response_metadata"]["next_cursor"] == ""
    with pytest.raises(SlackApiError) as caught:
        client.reactions_add(
            channel="C0000GEN", timestamp=replies[0]["ts"], name="eyes"
        )
    assert caught.value.response["error"] == "already_reacted"


def test_sdk_channel_metadata_events(base_url: str, world_url: str) -> None:
    from chatter.models import Message

    sdk = WebClient(token="xoxp-ana", base_url=base_url, retry_handlers=[])
    ben = WebClient(token="xoxp-ben", base_url=base_url, retry_handlers=[])
    channel = payload(sdk.conversations_create(name="history-test", is_private=True))[
        "channel"
    ]["id"]
    sdk.conversations_invite(channel=channel, users="U0000BEN")
    sdk.conversations_rename(channel=channel, name="history-renamed")
    ben.conversations_setTopic(channel=channel, topic="Plan")
    sdk.conversations_setPurpose(channel=channel, purpose="Build")
    sdk.conversations_rename(channel=channel, name="history-renamed")
    sdk.conversations_setTopic(channel=channel, topic="Plan")
    sdk.conversations_setPurpose(channel=channel, purpose="Build")
    rejected: list[tuple[Callable[[], Any], str]] = [
        (
            lambda: ben.conversations_rename(channel="C0000GEN", name="unauthorized"),
            "not_authorized",
        ),
        (
            lambda: sdk.conversations_rename(channel=channel, name="Invalid Name"),
            "invalid_name_specials",
        ),
        (
            lambda: sdk.conversations_setTopic(channel=channel, topic="x" * 251),
            "too_long",
        ),
        (
            lambda: WebClient(
                token="xoxp-dia", base_url=base_url, retry_handlers=[]
            ).conversations_setPurpose(channel=channel, purpose="secret"),
            "channel_not_found",
        ),
    ]
    for operation, error in rejected:
        with pytest.raises(SlackApiError) as caught:
            operation()
        assert caught.value.response["error"] == error
    events = payload(sdk.conversations_history(channel=channel))["messages"]
    assert [event["subtype"] for event in reversed(events)] == [
        "channel_join",
        "channel_name",
        "channel_topic",
        "channel_purpose",
    ]
    join, rename, topic, purpose = reversed(events)
    assert (join["user"], join["inviter"]) == ("U0000BEN", "U0000ANA")
    assert (rename["user"], rename["old_name"], rename["name"]) == (
        "U0000ANA",
        "history-test",
        "history-renamed",
    )
    assert (topic["user"], topic["topic"]) == ("U0000BEN", "Plan")
    assert (purpose["user"], purpose["purpose"]) == ("U0000ANA", "Build")
    assert rename["ts"] < topic["ts"] < purpose["ts"]
    assert all(event["type"] == "message" and event["text"] for event in events)
    for operation in [
        lambda: sdk.chat_update(channel=channel, ts=rename["ts"], text="forged"),
        lambda: sdk.chat_delete(channel=channel, ts=rename["ts"]),
        lambda: sdk.reactions_add(channel=channel, timestamp=rename["ts"], name="wave"),
        lambda: sdk.chat_postMessage(
            channel=channel, thread_ts=rename["ts"], text="reply"
        ),
    ]:
        with pytest.raises(SlackApiError):
            operation()
    engine = create_engine(world_url)
    try:
        with Session(engine) as session:
            rows = session.exec(
                select(Message)
                .where(Message.channel_id == channel)
                .order_by(col(Message.ts))
            ).all()
            assert [
                (row.subtype, row.user_id, row.old_value, row.new_value) for row in rows
            ] == [
                ("channel_join", "U0000BEN", "U0000ANA", None),
                ("channel_name", "U0000ANA", "history-test", "history-renamed"),
                ("channel_topic", "U0000BEN", "", "Plan"),
                ("channel_purpose", "U0000ANA", "", "Build"),
            ]
    finally:
        engine.dispose()


def test_sdk_public_object_contract(base_url: str, world_url: str) -> None:
    from chatter.models import Member, WorldMeta

    engine = create_engine(world_url)
    try:
        with Session(engine) as session:
            team = session.get(WorldMeta, "team_id")
            ana = session.get(User, "U0000ANA")
            assert team is not None and ana is not None
            team.value = "TCHANGED"
            ana.real_name = "José 李"
            ana.display_name = "Zoë 王"
            ana.tz = "Asia/Kolkata"
            ana.tz_label = "India Standard Time"
            ana.tz_offset = 19800
            ana.is_admin = True
            ana.locale = "fr-FR"
            session.add_all([team, ana])
            session.commit()
        sdk = WebClient(token="xoxp-ana", base_url=base_url, retry_handlers=[])
        outsider = WebClient(token="xoxp-ben", base_url=base_url, retry_handlers=[])
        assert payload(sdk.auth_test())["team_id"] == "TCHANGED"
        user = payload(sdk.users_info(user="U0000ANA", include_locale=True))["user"]
        assert (user["team_id"], user["profile"]["team"]) == ("TCHANGED", "TCHANGED")
        assert (
            user["profile"]["real_name_normalized"],
            user["profile"]["display_name_normalized"],
        ) == ("José ", "Zoë ")
        assert (
            user["tz"],
            user["tz_label"],
            user["tz_offset"],
            user["is_admin"],
            user["locale"],
        ) == ("Asia/Kolkata", "India Standard Time", 19800, True, "fr-FR")
        assert "locale" not in payload(sdk.users_info(user="U0000ANA"))["user"]
        users = [
            u for page in sdk.users_list(limit=1) for u in payload(page)["members"]
        ]
        assert next(u for u in users if u["id"] == "U0000ANA")["team_id"] == "TCHANGED"
        created = payload(
            sdk.conversations_create(name="contract-test", is_private=True)
        )["channel"]
        renamed = payload(
            sdk.conversations_rename(channel=created["id"], name="contract-renamed")
        )["channel"]
        assert renamed["name_normalized"] == "contract-renamed"
        assert renamed["context_team_id"] == "TCHANGED" and renamed["is_channel"]
        with pytest.raises(SlackApiError) as error:
            outsider.conversations_info(channel=created["id"])
        assert error.value.response["error"] == "channel_not_found"
        listed = [
            c
            for page in sdk.conversations_list(
                types="public_channel,private_channel", limit=1
            )
            for c in payload(page)["channels"]
        ]
        assert any(
            c["id"] == created["id"] and c["name_normalized"] == "contract-renamed"
            for c in listed
        )
        assert all(c["context_team_id"] == "TCHANGED" for c in listed)
        assert (
            payload(sdk.conversations_info(channel="C0000GEN"))["channel"][
                "name_normalized"
            ]
            == "general"
        )
        opened = payload(
            sdk.conversations_open(users="U0000CHO,U0000BEN", return_im=True)
        )["channel"]
        assert opened["members"] == ["U0000CHO", "U0000BEN", "U0000ANA"]
        assert opened["is_mpim"] and opened["is_channel"]
        reverse = payload(
            sdk.conversations_open(users="U0000BEN,U0000CHO", return_im=True)
        )["channel"]
        assert reverse["id"] == opened["id"]
        assert reverse["members"] == ["U0000BEN", "U0000CHO", "U0000ANA"]
        assert set(
            payload(sdk.conversations_info(channel=opened["id"]))["channel"]["members"]
        ) == set(opened["members"])
        dm = payload(sdk.conversations_open(users="U0000BEN", return_im=True))[
            "channel"
        ]
        self_dm = payload(sdk.conversations_open(users="U0000ANA", return_im=True))[
            "channel"
        ]
        assert dm["user"] == "U0000BEN" and set(dm["members"]) == {
            "U0000ANA",
            "U0000BEN",
        }
        assert self_dm["user"] == "U0000ANA" and self_dm["members"] == ["U0000ANA"]
        bot = WebClient(token="xoxb-opsbot", base_url=base_url, retry_handlers=[])
        bot_group = payload(
            bot.conversations_open(users="U0000ANA,U0000BEN", return_im=True)
        )["channel"]
        assert bot_group["is_channel"] and bot_group["is_mpim"]
        with Session(engine) as session:
            assert set(
                session.exec(
                    select(Member.user_id).where(Member.channel_id == opened["id"])
                ).all()
            ) == set(opened["members"])
    finally:
        engine.dispose()


def test_real_socket_concurrent_posts_have_consecutive_timestamps(
    base_url: str,
) -> None:
    barrier = threading.Barrier(20)

    def post(index: int) -> dict[str, Any]:
        client = WebClient(token="xoxp-ana", base_url=base_url)
        barrier.wait(timeout=10)
        response = client.chat_postMessage(channel="C0000GEN", text=f"Post {index}")
        assert response.status_code == 200
        assert response["ok"] is True
        assert isinstance(response.data, dict)
        return dict(response.data)

    with ThreadPoolExecutor(max_workers=20) as pool:
        posted = list(pool.map(post, range(20)))
    assert sorted(message["ts"] for message in posted) == [
        f"1793448000.{index:06d}" for index in range(20)
    ]
    history = payload(
        WebClient(token="xoxp-ana", base_url=base_url).conversations_history(
            channel="C0000GEN"
        )
    )
    assert {message["text"] for message in history["messages"][:20]} == {
        f"Post {index}" for index in range(20)
    }
