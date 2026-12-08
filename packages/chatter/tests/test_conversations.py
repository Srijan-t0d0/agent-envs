"""Visibility, projections and cursor stability for channel and timeline reads."""

import base64
import json
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, create_engine

from chatter.wire import encode_cursor
from chatter.world import Message


def call(
    client: TestClient, method: str, token: str = "xoxp-ana", **args: Any
) -> dict[str, Any]:
    response = client.post(
        f"/api/conversations.{method}",
        headers={"Authorization": f"Bearer {token}"},
        json=args,
    )
    assert response.status_code == 200
    body: dict[str, Any] = response.json()
    return body


@pytest.mark.parametrize(
    ("token", "visible", "member"),
    [
        (
            "xoxp-ana",
            ["C0000ENG", "C0000GEN", "C0000LDS", "C0000OLD", "C0000RND"],
            ["C0000ENG", "C0000GEN", "C0000LDS", "C0000OLD"],
        ),
        (
            "xoxp-ben",
            ["C0000ENG", "C0000GEN", "C0000OLD", "C0000RND"],
            ["C0000ENG", "C0000GEN", "C0000OLD", "C0000RND"],
        ),
        (
            "xoxp-cho",
            ["C0000ENG", "C0000GEN", "C0000OLD", "C0000RND"],
            ["C0000GEN", "C0000RND"],
        ),
        (
            "xoxp-dia",
            ["C0000ENG", "C0000GEN", "C0000LDS", "C0000OLD", "C0000RND"],
            ["C0000GEN", "C0000LDS"],
        ),
        (
            "xoxb-opsbot",
            ["C0000ENG", "C0000GEN", "C0000OLD", "C0000RND"],
            ["C0000ENG", "C0000GEN"],
        ),
    ],
)
def test_visibility_table(
    client: TestClient, token: str, visible: list[str], member: list[str]
) -> None:
    listed = call(client, "list", token, types="public_channel,private_channel")
    assert listed["ok"] is True
    assert [channel["id"] for channel in listed["channels"]] == visible
    assert [
        channel["id"] for channel in listed["channels"] if channel["is_member"]
    ] == member
    for channel_id in [
        "C0000ENG",
        "C0000GEN",
        "C0000LDS",
        "C0000OLD",
        "C0000RND",
        "CABSENT",
    ]:
        history = call(client, "history", token, channel=channel_id)
        if channel_id not in visible:
            assert history == {"ok": False, "error": "channel_not_found"}
        elif channel_id not in member and token.startswith("xoxb-"):
            assert history == {"ok": False, "error": "not_in_channel"}
        else:
            # Users may read public channels they have not joined (Slack preview).
            assert history["ok"] is True


def test_info_and_members_visibility_and_pagination(
    client: TestClient, world_url: str
) -> None:
    from sqlmodel import select

    from chatter.models import Member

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
        info = call(client, "info", channel="C0000GEN", include_num_members=True)
        assert info["channel"]["num_members"] == len(expected)
        assert "num_members" not in call(client, "info", channel="C0000GEN")["channel"]
        result = []
        cursor = ""
        while True:
            page = call(client, "members", channel="C0000GEN", limit=1, cursor=cursor)
            result.extend(page["members"])
            cursor = page["response_metadata"]["next_cursor"]
            if not cursor:
                break
        assert result == expected
        assert (
            call(client, "members", channel="C0000GEN", cursor="bad")["error"]
            == "invalid_cursor"
        )
        for method in ("info", "members"):
            assert call(client, method, "xoxp-ben", channel="C0000LDS") == {
                "ok": False,
                "error": "channel_not_found",
            }
            assert call(client, method, "xoxp-cho", channel="C0000ENG")["ok"]
    finally:
        engine.dispose()


@pytest.mark.parametrize("verb", ["GET", "POST"])
@pytest.mark.parametrize("method", ["list", "history"])
def test_verbs_and_auth(client: TestClient, verb: str, method: str) -> None:
    for token, error in [(None, "not_authed"), ("bad", "invalid_auth")]:
        headers = {} if token is None else {"Authorization": f"Bearer {token}"}
        response = client.request(verb, f"/api/conversations.{method}", headers=headers)
        assert response.status_code == 200
        assert response.json() == {"ok": False, "error": error}
    response = client.request(
        verb,
        f"/api/conversations.{method}",
        params={"channel": "C0000GEN", "token": "xoxp-ana"},
    )
    assert response.status_code == 200
    assert response.json()["ok"] is True


def test_channel_projection_and_filters(client: TestClient) -> None:
    default = call(client, "list")
    assert [channel["id"] for channel in default["channels"]] == [
        "C0000ENG",
        "C0000GEN",
        "C0000OLD",
        "C0000RND",
    ]
    assert default["response_metadata"] == {"next_cursor": ""}
    general = default["channels"][1]
    assert general == {
        "id": "C0000GEN",
        "name": "general",
        "name_normalized": "general",
        "context_team_id": "T0000CHAT",
        "created": 1790856000,
        "creator": "U0000ANA",
        "is_channel": True,
        "is_im": False,
        "is_mpim": False,
        "is_private": False,
        "is_archived": False,
        "is_member": True,
        "num_members": 5,
        "topic": {"value": "", "creator": "", "last_set": 0},
        "purpose": {"value": "", "creator": "", "last_set": 0},
    }
    private = call(client, "list", types="private_channel")
    assert [channel["id"] for channel in private["channels"]] == ["C0000LDS"]
    assert private["channels"][0]["num_members"] == 2
    assert call(client, "list", "xoxp-ben", types="private_channel")["channels"] == []
    filtered = call(client, "list", exclude_archived=True)
    assert [channel["id"] for channel in filtered["channels"]] == [
        "C0000ENG",
        "C0000GEN",
        "C0000RND",
    ]
    response = client.get(
        "/api/conversations.list",
        params={"token": "xoxp-ana", "exclude_archived": "false"},
    )
    assert response.json() == default


@pytest.mark.parametrize("method", ["list", "history"])
def test_limit_one_and_end_cursor(client: TestClient, method: str) -> None:
    key = "channels" if method == "list" else "messages"
    expected = (
        ["C0000ENG", "C0000GEN", "C0000OLD", "C0000RND"]
        if method == "list"
        else ["1793446200.000500", "1793444400.000200", "1793440800.000100"]
    )
    cursor = ""
    seen: list[str] = []
    cursors: set[str] = set()
    for index in range(len(expected)):
        page = call(client, method, channel="C0000GEN", limit=1, cursor=cursor)
        assert page["ok"] is True
        assert len(page[key]) == 1
        seen.append(page[key][0]["id" if method == "list" else "ts"])
        cursor = page["response_metadata"]["next_cursor"]
        assert isinstance(cursor, str)
        assert bool(cursor) == (index < len(expected) - 1)
        if method == "history":
            assert page["has_more"] is bool(cursor)
        if cursor:
            assert cursor not in cursors
            cursors.add(cursor)
    assert cursor == ""
    assert seen == expected


def test_archive_filter_keeps_empty_virtual_page(client: TestClient) -> None:
    cursor = ""
    pages: list[dict[str, Any]] = []
    for _ in range(4):
        page = call(client, "list", limit=1, exclude_archived=True, cursor=cursor)
        assert page["ok"] is True
        pages.append(page)
        cursor = page["response_metadata"]["next_cursor"]
    assert pages[2]["channels"] == []
    assert pages[2]["response_metadata"]["next_cursor"]
    assert pages[3]["channels"][0]["id"] == "C0000RND"
    assert cursor == ""


@pytest.mark.parametrize("method", ["list", "history"])
@pytest.mark.parametrize("limit", [0, -5, 10000])
def test_integer_limit_clamps(client: TestClient, method: str, limit: int) -> None:
    page = call(client, method, channel="C0000GEN", limit=limit)
    assert page["ok"] is True
    assert len(page["channels" if method == "list" else "messages"]) == (
        1 if limit < 1 else 4 if method == "list" else 3
    )


@pytest.mark.parametrize(
    ("method", "args", "error"),
    [
        ("list", {"limit": "bad"}, "invalid_limit"),
        ("list", {"limit": 1.5}, "invalid_limit"),
        ("list", {"limit": True}, "invalid_limit"),
        ("list", {"types": "unsupported"}, "invalid_types"),
        ("list", {"types": ["public_channel"]}, "invalid_types"),
        ("list", {"cursor": "bad"}, "invalid_cursor"),
        (
            "list",
            {"cursor": base64.urlsafe_b64encode(b"channel:\0").decode()},
            "invalid_cursor",
        ),
        ("list", {"cursor": {}}, "invalid_cursor"),
        ("list", {"cursor": encode_cursor("1793446200.000500")}, "invalid_cursor"),
        ("history", {}, "missing_argument"),
        ("history", {"channel": ""}, "missing_argument"),
        ("history", {"channel": None}, "missing_argument"),
        ("history", {"channel": []}, "invalid_arguments"),
        ("history", {"channel": "\0"}, "invalid_arguments"),
        ("history", {"channel": "\ud800"}, "invalid_arguments"),
        (
            "history",
            {
                "channel": "C0000GEN",
                "cursor": encode_cursor("999999999999999999999.000000"),
            },
            "invalid_cursor",
        ),
        ("history", {"channel": "C0000GEN", "cursor": "bad"}, "invalid_cursor"),
        (
            "history",
            {"channel": "C0000GEN", "cursor": encode_cursor("1.000000")},
            "invalid_cursor",
        ),
        ("history", {"channel": "C0000GEN", "limit": "bad"}, "invalid_limit"),
    ],
)
def test_read_errors(
    client: TestClient, method: str, args: dict[str, Any], error: str
) -> None:
    response = client.post(
        f"/api/conversations.{method}",
        headers={
            "Authorization": "Bearer xoxp-ana",
            "Content-Type": "application/json",
        },
        content=json.dumps(args),
    )
    assert response.status_code == 200
    assert response.json() == {"ok": False, "error": error}


def test_history_projection_excludes_replies(client: TestClient) -> None:
    page = call(client, "history", channel="C0000GEN")
    assert page["ok"] is True
    assert page["has_more"] is False
    assert page["response_metadata"] == {"next_cursor": ""}
    assert page["messages"] == [
        {
            "type": "message",
            "user": "U0000DIA",
            "text": "Lunch order closes at noon.",
            "ts": "1793446200.000500",
        },
        {
            "type": "message",
            "user": "U0000BEN",
            "text": "Standup moves to 10:30 tomorrow.",
            "ts": "1793444400.000200",
            "thread_ts": "1793444400.000200",
            "reply_count": 2,
            "reactions": [{"name": "thumbsup", "users": ["U0000ANA"], "count": 1}],
        },
        {
            "type": "message",
            "user": "U0000ANA",
            "text": "Welcome to Chatter! Say hi in this channel.",
            "ts": "1793440800.000100",
            "reactions": [
                {"name": "wave", "users": ["U0000BEN", "U0000CHO"], "count": 2},
                {"name": "tada", "users": ["U0000DIA"], "count": 1},
            ],
        },
    ]


def test_history_cursor_survives_new_message(
    client: TestClient, world_url: str
) -> None:
    first = call(client, "history", channel="C0000GEN", limit=1)
    cursor = first["response_metadata"]["next_cursor"]
    engine = create_engine(world_url)
    try:
        with Session(engine) as session:
            session.add(
                Message(
                    channel_id="C0000GEN",
                    ts=1_793_448_000_000_001,
                    user_id="U0000ANA",
                    text="New timeline message",
                )
            )
            session.commit()
    finally:
        engine.dispose()
    rest = call(client, "history", channel="C0000GEN", limit=1, cursor=cursor)
    assert rest["messages"][0]["ts"] == "1793444400.000200"
    last = call(
        client,
        "history",
        channel="C0000GEN",
        limit=1,
        cursor=rest["response_metadata"]["next_cursor"],
    )
    assert [message["ts"] for message in last["messages"]] == ["1793440800.000100"]
    assert last["has_more"] is False
    latest = call(client, "history", channel="C0000GEN", limit=1)
    assert latest["messages"][0]["ts"] == "1793448000.000001"


def test_cursor_kinds_are_separate(client: TestClient) -> None:
    cursor = call(client, "list", limit=1)["response_metadata"]["next_cursor"]
    assert call(client, "history", channel="C0000GEN", cursor=cursor) == {
        "ok": False,
        "error": "invalid_cursor",
    }
