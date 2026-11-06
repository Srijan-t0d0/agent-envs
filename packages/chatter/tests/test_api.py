"""HTTP contract tests, including an unchanged Slack SDK on a real socket."""

import json
import socket
import threading
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
import uvicorn
from fastapi.testclient import TestClient
from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError
from sqlmodel import Session, col, create_engine, select
from sqlmodel.ext.asyncio.session import AsyncSession

from chatter.api import METHODS, create_app, require
from chatter.models import Reaction
from chatter.wire import ApiError
from chatter.world import User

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
        assert client.reactions_add(channel=channel, timestamp=timestamp, name="eyes")[
            "ok"
        ]
        messages = client.conversations_replies(channel=channel, ts=parent)["messages"]
        assert any(
            r["name"] == "eyes" and "U0000ANA" in r["users"]
            for m in messages
            if m["ts"] == timestamp
            for r in m.get("reactions", [])
        )
        assert client.reactions_remove(
            channel=channel, timestamp=timestamp, name="eyes"
        )["ok"]
        messages = client.conversations_replies(channel=channel, ts=parent)["messages"]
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
    assert client.reactions_add(channel=channel, timestamp=reply, name="eyes")["ok"]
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
        dict(page.data)
        for page in client.conversations_list(
            limit=1, types="public_channel,private_channel"
        )
    ]
    assert len(channel_pages) == 5
    assert [
        channel["id"] for page in channel_pages for channel in page["channels"]
    ] == ["C0000ENG", "C0000GEN", "C0000LDS", "C0000OLD", "C0000RND"]
    history_pages = [
        dict(page.data)
        for page in client.conversations_history(channel="C0000GEN", limit=1)
    ]
    assert len(history_pages) == 3
    assert [
        message["ts"] for page in history_pages for message in page["messages"]
    ] == ["1793446200.000500", "1793444400.000200", "1793440800.000100"]
    for page in [channel_pages[-1], history_pages[-1]]:
        assert page["response_metadata"]["next_cursor"] == ""


def test_sdk_thread_and_reaction_methods(base_url: str) -> None:
    client = WebClient(token="xoxp-ana", base_url=base_url)
    parent = client.chat_postMessage(channel="C0000GEN", text="New thread")
    assert parent["ok"] is True
    replies = [
        client.chat_postMessage(
            channel="C0000GEN", text=f"Reply {index}", thread_ts=parent["ts"]
        )
        for index in range(3)
    ]
    assert all(reply["message"]["thread_ts"] == parent["ts"] for reply in replies)
    assert client.reactions_add(
        channel="C0000GEN", timestamp=replies[0]["ts"], name="eyes"
    ).data == {"ok": True}
    pages = [
        dict(page.data)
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
    history = WebClient(token="xoxp-ana", base_url=base_url).conversations_history(
        channel="C0000GEN"
    )
    assert {message["text"] for message in history["messages"][:20]} == {
        f"Post {index}" for index in range(20)
    }
