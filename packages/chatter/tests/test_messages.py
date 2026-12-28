"""Message writes, thread paging and persisted reactions."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, create_engine, select
from sqlmodel.ext.asyncio.session import AsyncSession

from chatter import seed
from chatter.models import Emoji, Message, Reaction, WorldMeta
from chatter.wire import encode_cursor

CHANNEL = "C0000GEN"
PARENT = "1793444400.000200"
REPLY = "1793444460.000300"
WELCOME = "1793440800.000100"


def call(
    client: TestClient, method: str, token: str = "xoxp-ana", **args: Any
) -> dict[str, Any]:
    response = client.post(
        f"/api/{method}",
        headers={"Authorization": f"Bearer {token}"},
        json=args,
    )
    assert response.status_code == 200
    body: dict[str, Any] = response.json()
    return body


def test_post_frozen_clock_per_channel(client: TestClient, world_url: str) -> None:
    for channel, ts in [
        (CHANNEL, "1793448000.000000"),
        (CHANNEL, "1793448000.000001"),
        ("C0000ENG", "1793448000.000000"),
    ]:
        posted = call(client, "chat.postMessage", channel=channel, text="  Hello!\n")
        assert posted == {
            "ok": True,
            "channel": channel,
            "ts": ts,
            "message": {
                "type": "message",
                "user": "U0000ANA",
                "text": "  Hello!\n",
                "ts": ts,
            },
        }
    engine = create_engine(world_url)
    try:
        with Session(engine) as session:
            clock = session.get(WorldMeta, "clock_us")
            assert clock is not None and clock.value == str(seed.CLOCK_US)
            stored = session.get(Message, (CHANNEL, seed.CLOCK_US + 1))
            assert stored is not None and stored.text == "  Hello!\n"
    finally:
        engine.dispose()
    history = call(client, "conversations.history", channel=CHANNEL)
    assert [message["ts"] for message in history["messages"][:2]] == [
        "1793448000.000001",
        "1793448000.000000",
    ]


def test_post_reply_to_reply_resolves_parent(client: TestClient) -> None:
    posted = call(
        client,
        "chat.postMessage",
        channel=CHANNEL,
        text="Following up",
        thread_ts=REPLY,
    )
    assert posted["ok"] is True
    assert posted["message"]["thread_ts"] == PARENT
    assert posted["message"]["user"] == "U0000ANA"
    by_reply = call(client, "conversations.replies", channel=CHANNEL, ts=posted["ts"])
    by_parent = call(client, "conversations.replies", channel=CHANNEL, ts=PARENT)
    assert by_reply == by_parent
    assert by_parent["messages"][0]["reply_count"] == 3
    assert by_parent["messages"][0]["thread_ts"] == PARENT
    assert by_parent["messages"][-1] == posted["message"]
    assert all(message["thread_ts"] == PARENT for message in by_parent["messages"])
    history = call(client, "conversations.history", channel=CHANNEL)
    assert posted["ts"] not in [message["ts"] for message in history["messages"]]
    assert history["messages"][1]["reply_count"] == 3


@pytest.mark.parametrize("limit", [1, 2])
@pytest.mark.parametrize("ts", [PARENT, REPLY])
def test_replies_pages(client: TestClient, limit: int, ts: str) -> None:
    cursor = ""
    messages: list[dict[str, Any]] = []
    for index in range((3 + limit - 1) // limit):
        page = call(
            client,
            "conversations.replies",
            channel=CHANNEL,
            ts=ts,
            limit=limit,
            cursor=cursor,
        )
        assert page["ok"] is True
        messages.extend(page["messages"])
        cursor = page["response_metadata"]["next_cursor"]
        assert isinstance(cursor, str)
        assert page["has_more"] is bool(cursor)
        assert bool(cursor) == (index < (3 + limit - 1) // limit - 1)
    assert [message["ts"] for message in messages] == [
        PARENT,
        REPLY,
        "1793444520.000400",
    ]
    assert messages[0]["reply_count"] == 2
    assert all(message["thread_ts"] == PARENT for message in messages)


def test_replies_single_parent_has_thread_ts(client: TestClient) -> None:
    page = call(client, "conversations.replies", channel=CHANNEL, ts=WELCOME)
    assert page["ok"] is True
    assert len(page["messages"]) == 1
    assert page["messages"][0]["ts"] == WELCOME
    assert page["messages"][0]["thread_ts"] == WELCOME
    assert page["has_more"] is False
    assert page["response_metadata"] == {"next_cursor": ""}


def test_replies_default_and_clamped_limits(client: TestClient, world_url: str) -> None:
    engine = create_engine(world_url)
    try:
        with Session(engine) as session:
            session.add_all(
                [
                    Message(
                        channel_id=CHANNEL,
                        ts=seed.CLOCK_US + index,
                        user_id="U0000ANA",
                        text=str(index),
                        thread_ts=1_793_444_400_000_200,
                    )
                    for index in range(1000)
                ]
            )
            session.commit()
    finally:
        engine.dispose()
    cases: list[tuple[dict[str, Any], int]] = [
        ({}, 999),
        ({"limit": 1000}, 999),
        ({"limit": 100000}, 999),
        ({"limit": 0}, 1),
        ({"limit": -5}, 1),
    ]
    for args, expected in cases:
        page = call(client, "conversations.replies", channel=CHANNEL, ts=PARENT, **args)
        assert page["ok"] is True
        assert len(page["messages"]) == expected
        assert page["messages"][0]["ts"] == PARENT
        assert page["has_more"] is True
        last = call(
            client,
            "conversations.replies",
            channel=CHANNEL,
            ts=PARENT,
            cursor=page["response_metadata"]["next_cursor"],
        )
        assert last["messages"][0]["ts"] != PARENT


@pytest.mark.parametrize(
    ("token", "args", "error"),
    [
        ("xoxp-ana", {"thread_ts": "bad"}, "missing_argument"),
        ("xoxp-ana", {"channel": ""}, "missing_argument"),
        ("xoxp-ana", {"channel": None}, "missing_argument"),
        ("xoxp-ana", {"channel": []}, "invalid_arguments"),
        ("xoxp-ana", {"channel": "CABSENT"}, "channel_not_found"),
        ("xoxp-ben", {"channel": "C0000LDS"}, "channel_not_found"),
        ("xoxp-ana", {"channel": "C0000RND"}, "not_in_channel"),
        ("xoxp-cho", {"channel": "C0000OLD"}, "not_in_channel"),
        ("xoxp-ana", {"channel": "C0000OLD"}, "is_archived"),
        ("xoxp-ana", {"channel": CHANNEL, "thread_ts": "bad"}, "no_text"),
        ("xoxp-ana", {"channel": CHANNEL, "text": "", "thread_ts": []}, "no_text"),
        ("xoxp-ana", {"channel": CHANNEL, "text": None}, "no_text"),
        ("xoxp-ana", {"channel": CHANNEL, "text": 5}, "invalid_arguments"),
        *[
            (
                "xoxp-ana",
                {"channel": CHANNEL, "text": "Hi", "thread_ts": value},
                "invalid_arguments",
            )
            for value in [
                "bad",
                "1.000000",
                "1793445000.000200",
                [],
                5,
                "999999999999999999999.000000",
            ]
        ],
    ],
)
def test_post_error_precedence_and_no_insert(
    client: TestClient, world_url: str, token: str, args: dict[str, Any], error: str
) -> None:
    engine = create_engine(world_url)
    try:
        with Session(engine) as session:
            before = session.exec(select(func.count()).select_from(Message)).one()
        assert call(client, "chat.postMessage", token, **args) == {
            "ok": False,
            "error": error,
        }
        with Session(engine) as session:
            assert (
                session.exec(select(func.count()).select_from(Message)).one() == before
            )
    finally:
        engine.dispose()


@pytest.mark.parametrize(
    ("token", "args", "error"),
    [
        ("xoxp-ana", {"cursor": "bad"}, "missing_argument"),
        ("xoxp-ana", {"channel": "CABSENT", "cursor": "bad"}, "channel_not_found"),
        ("xoxp-ben", {"channel": "C0000LDS", "cursor": "bad"}, "channel_not_found"),
        # Public channels are readable without joining (Slack preview).
        ("xoxp-ana", {"channel": "C0000RND", "cursor": "bad"}, "missing_argument"),
        ("xoxp-ana", {"channel": CHANNEL, "cursor": "bad"}, "missing_argument"),
        *[
            (
                "xoxp-ana",
                {"channel": CHANNEL, "ts": value, "cursor": "bad"},
                "thread_not_found",
            )
            for value in ["bad", "1.000000", [], 3, "999999999999999999999.000000"]
        ],
        *[
            (
                "xoxp-ana",
                {"channel": CHANNEL, "ts": PARENT, "cursor": value},
                "invalid_cursor",
            )
            for value in ["bad", {}, encode_cursor(WELCOME), encode_cursor("1.000000")]
        ],
    ],
)
def test_replies_error_precedence(
    client: TestClient, token: str, args: dict[str, Any], error: str
) -> None:
    assert call(client, "conversations.replies", token, **args) == {
        "ok": False,
        "error": error,
    }


@pytest.mark.parametrize("limit", [True, 1.5, "bad"])
def test_replies_invalid_limit(client: TestClient, limit: Any) -> None:
    assert call(
        client, "conversations.replies", channel=CHANNEL, ts=PARENT, limit=limit
    ) == {
        "ok": False,
        "error": "invalid_limit",
    }


def test_reactions_persist_group_and_preserve_user_order(
    client: TestClient, world_url: str
) -> None:
    for token, name in [
        ("xoxp-ana", "wave"),
        ("xoxp-ben", "tada"),
        ("xoxp-ana", "eyes"),
    ]:
        assert call(
            client,
            "reactions.add",
            token,
            channel=CHANNEL,
            timestamp=WELCOME,
            name=name,
        ) == {"ok": True}
    assert call(
        client, "reactions.add", channel=CHANNEL, timestamp=WELCOME, name="wave"
    ) == {"ok": False, "error": "already_reacted"}
    page = call(client, "conversations.replies", channel=CHANNEL, ts=WELCOME)
    assert page["messages"][0]["reactions"] == [
        {"name": "wave", "users": ["U0000BEN", "U0000CHO", "U0000ANA"], "count": 3},
        {"name": "tada", "users": ["U0000DIA", "U0000BEN"], "count": 2},
        {"name": "eyes", "users": ["U0000ANA"], "count": 1},
    ]
    assert call(
        client, "reactions.add", channel=CHANNEL, timestamp=REPLY, name="heart"
    ) == {"ok": True}
    replies = call(client, "conversations.replies", channel=CHANNEL, ts=PARENT)
    assert replies["messages"][1]["reactions"] == [
        {"name": "heart", "users": ["U0000ANA"], "count": 1},
    ]
    engine = create_engine(world_url)
    try:
        with Session(engine) as session:
            assert len(session.exec(select(Reaction)).all()) == len(seed.REACTIONS) + 4
    finally:
        engine.dispose()


def test_reactions_accept_full_standard_emoji_set(client: TestClient) -> None:
    for name in ("pizza", "man-raising-hand", "flag-in", "+1", "wave::skin-tone-4"):
        assert call(
            client, "reactions.add", channel=CHANNEL, timestamp=WELCOME, name=name
        ) == {"ok": True}
        assert call(
            client, "reactions.remove", channel=CHANNEL, timestamp=WELCOME, name=name
        ) == {"ok": True}
    assert call(
        client,
        "reactions.add",
        channel=CHANNEL,
        timestamp=WELCOME,
        name="pizza::skin-tone-2",
    ) == {"ok": False, "error": "invalid_name"}


def test_reactions_uses_world_emoji_registry(
    client: TestClient, world_url: str
) -> None:
    engine = create_engine(world_url)
    try:
        with Session(engine) as session:
            session.add(Emoji(name="local_mark"))
            removed = session.get(Emoji, "rocket")
            assert removed is not None
            session.delete(removed)
            session.commit()
        assert call(
            client,
            "reactions.add",
            channel=CHANNEL,
            timestamp=WELCOME,
            name="local_mark",
        ) == {"ok": True}
        assert call(
            client, "reactions.add", channel=CHANNEL, timestamp=WELCOME, name="rocket"
        ) == {"ok": False, "error": "invalid_name"}
    finally:
        engine.dispose()


@pytest.mark.parametrize(
    ("token", "args", "error"),
    [
        ("xoxp-ana", {}, "missing_argument"),
        ("xoxp-ana", {"channel": "CABSENT"}, "channel_not_found"),
        ("xoxp-ben", {"channel": "C0000LDS"}, "channel_not_found"),
        ("xoxp-ana", {"channel": "C0000RND"}, "no_permission"),
        ("xoxp-cho", {"channel": "C0000OLD"}, "no_permission"),
        ("xoxp-ana", {"channel": "C0000OLD"}, "is_archived"),
        ("xoxp-ana", {"channel": CHANNEL}, "missing_argument"),
        *[
            ("xoxp-ana", {"channel": CHANNEL, "timestamp": value}, "bad_timestamp")
            for value in ["bad", [], 3, "999999999999999999999.000000"]
        ],
        (
            "xoxp-ana",
            {"channel": CHANNEL, "timestamp": "1.000000"},
            "message_not_found",
        ),
        ("xoxp-ana", {"channel": CHANNEL, "timestamp": WELCOME}, "missing_argument"),
        *[
            (
                "xoxp-ana",
                {"channel": CHANNEL, "timestamp": WELCOME, "name": value},
                "invalid_name",
            )
            for value in ["absent", ":wave:", [], 3]
        ],
        (
            "xoxp-ben",
            {"channel": CHANNEL, "timestamp": WELCOME, "name": "wave"},
            "already_reacted",
        ),
    ],
)
def test_reactions_error_precedence(
    client: TestClient, token: str, args: dict[str, Any], error: str
) -> None:
    assert call(client, "reactions.add", token, **args) == {"ok": False, "error": error}


def test_remove_from_archived_channel(client: TestClient, world_url: str) -> None:
    engine = create_engine(world_url)
    try:
        with Session(engine) as session:
            timestamp = session.exec(
                select(Message.ts).where(Message.channel_id == "C0000OLD")
            ).first()
            assert timestamp is not None
            session.add(
                Reaction(
                    channel_id="C0000OLD",
                    message_ts=timestamp,
                    name="eyes",
                    user_id="U0000ANA",
                )
            )
            session.commit()
        ts = f"{timestamp // 1000000}.{timestamp % 1000000:06d}"
        assert call(
            client, "reactions.remove", channel="C0000OLD", timestamp=ts, name="eyes"
        ) == {"ok": True}
        assert call(
            client, "reactions.add", channel="C0000OLD", timestamp=ts, name="eyes"
        ) == {"ok": False, "error": "is_archived"}
    finally:
        engine.dispose()


@pytest.mark.parametrize(
    ("token", "args", "error"),
    [
        ("xoxp-ana", {"file": None}, "invalid_arguments"),
        ("xoxp-ana", {"file_comment": ""}, "invalid_arguments"),
        ("xoxp-ana", {}, "no_item_specified"),
        ("xoxp-ana", {"channel": [], "timestamp": ""}, "no_item_specified"),
        ("xoxp-ana", {"channel": [], "timestamp": "1"}, "invalid_arguments"),
        ("xoxp-ben", {"channel": "C0000LDS", "timestamp": "bad"}, "channel_not_found"),
        ("xoxp-ana", {"channel": "C0000RND", "timestamp": "bad"}, "no_permission"),
        ("xoxp-ana", {"channel": CHANNEL, "timestamp": {}}, "bad_timestamp"),
        (
            "xoxp-ana",
            {"channel": CHANNEL, "timestamp": "1.000000"},
            "message_not_found",
        ),
        ("xoxp-ana", {"channel": CHANNEL, "timestamp": WELCOME}, "missing_argument"),
        (
            "xoxp-ana",
            {"channel": CHANNEL, "timestamp": WELCOME, "name": []},
            "invalid_name",
        ),
        (
            "xoxp-ana",
            {"channel": CHANNEL, "timestamp": WELCOME, "name": "unknown"},
            "invalid_name",
        ),
        (
            "xoxp-ana",
            {"channel": CHANNEL, "timestamp": WELCOME, "name": "wave"},
            "no_reaction",
        ),
    ],
)
def test_remove_errors_preserve_rows(
    client: TestClient, world_url: str, token: str, args: dict[str, Any], error: str
) -> None:
    engine = create_engine(world_url)
    try:
        with Session(engine) as session:
            before = [
                r.model_dump()
                for r in session.exec(select(Reaction).order_by(col(Reaction.id))).all()
            ]
        assert call(client, "reactions.remove", token, **args) == {
            "ok": False,
            "error": error,
        }
        with Session(engine) as session:
            assert [
                r.model_dump()
                for r in session.exec(select(Reaction).order_by(col(Reaction.id))).all()
            ] == before
    finally:
        engine.dispose()


def test_reactions_does_not_translate_other_integrity_errors(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    error = IntegrityError("INSERT", {}, RuntimeError("unrelated constraint"))

    async def fail_commit(session: AsyncSession) -> None:
        raise error

    monkeypatch.setattr(AsyncSession, "commit", fail_commit)
    with pytest.raises(IntegrityError) as caught:
        call(client, "reactions.add", channel=CHANNEL, timestamp=WELCOME, name="eyes")
    assert caught.value is error
