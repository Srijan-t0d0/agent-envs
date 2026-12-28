"""App identity/scopes, common SDK methods, shared UI/API state, reset."""

import socket
import threading
import time
from collections.abc import Iterator
from typing import Any

import pytest
import uvicorn
from chatter_client import json_reply
from fastapi.testclient import TestClient
from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError
from sqlalchemy import create_engine
from sqlmodel import Session

from chatter import seed
from chatter.api import METHODS
from chatter.models import Token
from chatter.scopes import METHOD_SCOPES
from chatter.ui import create_ui_app
from chatter.world import drop_world, fresh_world

BOT = "xoxb-opsbot"


def call(client: TestClient, token: str, method: str, **args: Any) -> dict[str, Any]:
    return json_reply(
        client.post(
            f"/api/{method}", headers={"Authorization": f"Bearer {token}"}, data=args
        )
    )


@pytest.fixture
def ui(world_url: str) -> Iterator[TestClient]:
    with TestClient(create_ui_app(world_url)) as client:
        yield client


def ui_get(client: TestClient, token: str, path: str, **params: Any) -> dict[str, Any]:
    return json_reply(
        client.get(path, headers={"Authorization": f"Bearer {token}"}, params=params)
    )


def test_every_method_declares_a_scope() -> None:
    assert set(METHOD_SCOPES) == set(METHODS)


def test_bot_identity_scopes_and_membership(ui: TestClient) -> None:
    auth = call(ui, BOT, "auth.test")
    assert auth["ok"] and auth["user_id"] == "U000BOT1"
    assert auth["bot_id"] == "B000OPS1" and auth["app_id"] == "A000OPS1"
    assert "bot_id" not in call(ui, "xoxp-ana", "auth.test")
    bot = call(ui, BOT, "bots.info", bot="B000OPS1")["bot"]
    assert bot["user_id"] == "U000BOT1" and bot["name"] == "Ops Bot"
    assert call(ui, "xoxp-ana", "bots.info", bot="B000OPS1")["bot"] == bot
    assert call(ui, "xoxp-ana", "bots.info", bot="BNOPE")["error"] == "bot_not_found"
    assert call(ui, "xoxp-ana", "users.info", user="U000BOT1")["user"]["is_bot"]

    # Scope denial: Slack's missing_scope with needed/provided, no data.
    denied = call(ui, BOT, "users.lookupByEmail", email="ana@chatter.test")
    assert denied["ok"] is False and denied["error"] == "missing_scope"
    assert denied["needed"] == "users:read.email"
    assert set(denied["provided"].split(",")) == set(seed.TOKEN_SCOPES[BOT])
    assert "user" not in denied
    assert call(ui, BOT, "search.messages", query="deploy")["error"] == "missing_scope"
    # Without users:read.email, emails are withheld from directory reads.
    assert (
        "email" not in call(ui, BOT, "users.info", user="U0000ANA")["user"]["profile"]
    )
    assert (
        call(ui, "xoxp-ben", "users.info", user="U0000ANA")["user"]["profile"]["email"]
        == "ana@chatter.test"
    )

    # Bot posts carry app attribution in the API and the UI read model.
    posted = call(ui, BOT, "chat.postMessage", channel="C0000GEN", text="Build green")
    assert posted["ok"], posted
    assert posted["message"]["bot_id"] == "B000OPS1"
    assert posted["message"]["bot_profile"]["app_id"] == "A000OPS1"
    shown = ui_get(ui, "xoxp-ana", "/ui/history", channel="C0000GEN")["messages"][0]
    assert shown["ts"] == posted["ts"] and shown["user"] == "U000BOT1"
    assert shown["bot_profile"]["name"] == "Ops Bot"
    human = call(ui, "xoxp-ana", "conversations.history", channel="C0000GEN")
    assert all(
        ("bot_id" in item) == (item["user"] == "U000BOT1") for item in human["messages"]
    )

    # Bots only see content of conversations they belong to.
    assert call(ui, BOT, "conversations.history", channel="C0000RND")["error"] == (
        "not_in_channel"
    )
    rnd_ts = "1793439000.000100"
    assert (
        call(ui, BOT, "reactions.get", channel="C0000RND", timestamp=rnd_ts)["error"]
        == "channel_not_found"
    )
    assert (
        call(ui, BOT, "chat.getPermalink", channel="C0000RND", message_ts=rnd_ts)[
            "error"
        ]
        == "channel_not_found"
    )
    assert call(ui, BOT, "conversations.info", channel="C0000LDS")["error"] == (
        "channel_not_found"
    )
    mine = call(ui, BOT, "users.conversations")
    assert [c["id"] for c in mine["channels"]] == ["C0000ENG", "C0000GEN"]
    assert call(ui, BOT, "conversations.join", channel="C0000RND")["ok"]
    assert call(ui, BOT, "reactions.get", channel="C0000RND", timestamp=rnd_ts)["ok"]


def test_common_sdk_methods(ui: TestClient) -> None:
    ana, ben = "xoxp-ana", "xoxp-ben"
    team = call(ui, ana, "team.info")["team"]
    assert team["id"] == "T0000CHAT" and team["name"] == "Chatter"

    found = call(ui, ana, "users.lookupByEmail", email="BEN@chatter.test")
    assert found["user"]["id"] == "U0000BEN"
    assert call(ui, ana, "users.lookupByEmail", email="x@y.z")["error"] == (
        "users_not_found"
    )

    link = call(
        ui, ana, "chat.getPermalink", channel="C0000GEN", message_ts="1793444460.000300"
    )
    assert link["permalink"] == (
        "https://chatter.test/archives/C0000GEN/p1793444460000300"
        "?thread_ts=1793444400.000200&cid=C0000GEN"
    )
    assert (
        call(ui, ana, "chat.getPermalink", channel="C0000GEN", message_ts="1.000001")[
            "error"
        ]
        == "message_not_found"
    )

    # Ephemeral: target sees it in the UI only; never in public history.
    eph = call(
        ui,
        ana,
        "chat.postEphemeral",
        channel="C0000GEN",
        user="U0000BEN",
        text="Only for Ben",
    )
    assert eph["ok"] and set(eph) == {"ok", "message_ts"}
    assert (
        call(
            ui, ana, "chat.postEphemeral", channel="C0000LDS", user="U0000BEN", text="x"
        )["error"]
        == "user_not_in_channel"
    )
    for token in (ana, ben):
        history = call(ui, token, "conversations.history", channel="C0000GEN")
        assert all(m["ts"] != eph["message_ts"] for m in history["messages"])
    ben_ui = ui_get(ui, ben, "/ui/history", channel="C0000GEN")["messages"]
    assert ben_ui[0]["ts"] == eph["message_ts"] and ben_ui[0]["is_ephemeral"]
    ana_ui = ui_get(ui, ana, "/ui/history", channel="C0000GEN")["messages"]
    assert all(m["ts"] != eph["message_ts"] for m in ana_ui)
    after = call(ui, ana, "chat.postMessage", channel="C0000GEN", text="next")
    assert after["ts"] > eph["message_ts"]

    # reactions.get / reactions.list with cursor pagination.
    got = call(
        ui, ben, "reactions.get", channel="C0000GEN", timestamp="1793440800.000100"
    )
    assert got["type"] == "message" and got["channel"] == "C0000GEN"
    assert {r["name"]: r["count"] for r in got["message"]["reactions"]} == {
        "wave": 2,
        "tada": 1,
    }
    assert call(
        ui,
        ben,
        "reactions.add",
        channel="C0000ENG",
        name="eyes",
        timestamp="1793445000.000200",
    )["ok"]
    first = call(ui, ben, "reactions.list", limit=1)
    assert [i["message"]["ts"] for i in first["items"]] == ["1793445000.000200"]
    cursor = first["response_metadata"]["next_cursor"]
    rest = call(ui, ben, "reactions.list", limit=10, cursor=cursor)
    assert [(i["channel"], i["message"]["ts"]) for i in rest["items"]] == [
        ("C0000ENG", "1793446800.000400"),
        ("C0000GEN", "1793440800.000100"),
    ]
    assert rest["response_metadata"]["next_cursor"] == ""
    # Another user's reactions are filtered to what the caller can read.
    assert call(ui, "xoxp-cho", "reactions.list", user="U0000BEN")["ok"]

    # users.conversations (incl. another user's, private filtered) + paging.
    own = call(
        ui, ana, "users.conversations", types="public_channel,private_channel", limit=2
    )
    ids = [c["id"] for c in own["channels"]]
    nxt = own["response_metadata"]["next_cursor"]
    while nxt:
        page = call(
            ui,
            ana,
            "users.conversations",
            types="public_channel,private_channel",
            limit=2,
            cursor=nxt,
        )
        ids += [c["id"] for c in page["channels"]]
        nxt = page["response_metadata"]["next_cursor"]
    assert ids == ["C0000ENG", "C0000GEN", "C0000LDS", "C0000OLD"]
    dia = call(
        ui,
        ben,
        "users.conversations",
        user="U0000DIA",
        types="public_channel,private_channel",
    )
    assert [c["id"] for c in dia["channels"]] == ["C0000GEN"]

    # conversations.kick
    assert (
        call(ui, ana, "conversations.kick", channel="C0000ENG", user="U0000ANA")[
            "error"
        ]
        == "cant_kick_self"
    )
    assert (
        call(ui, ana, "conversations.kick", channel="C0000GEN", user="U0000BEN")[
            "error"
        ]
        == "cant_kick_from_general"
    )
    assert call(ui, ana, "conversations.kick", channel="C0000ENG", user="U0000BEN")[
        "ok"
    ]
    assert (
        call(ui, ana, "conversations.kick", channel="C0000ENG", user="U0000BEN")[
            "error"
        ]
        == "not_in_channel"
    )
    assert (
        call(ui, ben, "conversations.info", channel="C0000ENG")["channel"]["is_member"]
        is False
    )

    # Cursor pagination on stars.list and files.list.
    for ts in ("1793440800.000100", "1793444400.000200"):
        assert call(ui, ana, "stars.add", channel="C0000GEN", timestamp=ts)["ok"]
    stars = call(ui, ana, "stars.list", limit=1)
    assert len(stars["items"]) == 1 and stars["response_metadata"]["next_cursor"]
    tail = call(
        ui, ana, "stars.list", limit=1, cursor=stars["response_metadata"]["next_cursor"]
    )
    assert len(tail["items"]) == 1 and tail["response_metadata"]["next_cursor"] == ""
    assert call(ui, ana, "stars.list", cursor="bad!")["error"] == "invalid_cursor"
    files = call(ui, ana, "files.list", limit=5)
    assert files["ok"] and files["response_metadata"] == {"next_cursor": ""}


@pytest.fixture
def server(world_url: str) -> Iterator[str]:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    url = f"http://127.0.0.1:{sock.getsockname()[1]}/api/"
    srv = uvicorn.Server(
        uvicorn.Config(create_ui_app(world_url), log_level="warning", ws="none")
    )
    thread = threading.Thread(target=srv.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    deadline = time.monotonic() + 5
    while not srv.started:
        assert thread.is_alive() and time.monotonic() < deadline
        time.sleep(0.01)
    try:
        yield url
    finally:
        srv.should_exit = True
        thread.join(5)
        sock.close()


def test_slack_sdk_bot_client(server: str) -> None:
    bot = WebClient(token=BOT, base_url=server, retry_handlers=[])
    user = WebClient(token="xoxp-ana", base_url=server, retry_handlers=[])
    assert bot.auth_test()["bot_id"] == "B000OPS1"
    assert bot.bots_info(bot="B000OPS1")["bot"]["app_id"] == "A000OPS1"
    assert bot.team_info()["team"]["id"] == "T0000CHAT"
    posted = bot.chat_postMessage(channel="C0000ENG", text="Deploy 413 started")
    assert posted["message"]["bot_profile"]["name"] == "Ops Bot"
    link = bot.chat_getPermalink(channel="C0000ENG", message_ts=posted["ts"])
    assert link["permalink"].endswith(posted["ts"].replace(".", ""))
    user.reactions_add(channel="C0000ENG", timestamp=posted["ts"], name="rocket")
    got = bot.reactions_get(channel="C0000ENG", timestamp=posted["ts"])
    assert got["message"]["reactions"][0]["users"] == ["U0000ANA"]
    eph = bot.chat_postEphemeral(channel="C0000GEN", user="U0000ANA", text="psst")
    assert eph["message_ts"]
    pages = [page["channels"] for page in user.users_conversations(limit=1)]
    assert [c[0]["id"] for c in pages] == ["C0000ENG", "C0000GEN", "C0000OLD"]
    assert user.users_lookupByEmail(email="dia@chatter.test")["user"]["id"] == (
        "U0000DIA"
    )
    with pytest.raises(SlackApiError) as denied:
        bot.users_lookupByEmail(email="dia@chatter.test")
    assert denied.value.response["error"] == "missing_scope"
    assert denied.value.response["needed"] == "users:read.email"
    with pytest.raises(SlackApiError) as hidden:
        bot.conversations_history(channel="C0000RND")
    assert hidden.value.response["error"] == "not_in_channel"


def test_bots_list_pins_only_where_they_are_members(ui: TestClient) -> None:
    ben, bot = "xoxp-ben", "xoxb-opsbot"
    posted = call(ui, ben, "chat.postMessage", channel="C0000RND", text="for members")
    message = {"channel": "C0000RND", "timestamp": posted["ts"]}
    assert call(ui, ben, "pins.add", **message)["ok"]
    assert call(ui, bot, "pins.list", channel="C0000RND")["error"] == "not_in_channel"

    # Ana has not joined either, but people can read public channels.
    pins = call(ui, "xoxp-ana", "pins.list", channel="C0000RND")["items"]
    assert [pin["message"]["text"] for pin in pins] == ["for members"]


def test_shared_ui_api_state(ui: TestClient) -> None:
    ben, ana = "xoxp-ben", "xoxp-ana"
    # API-authored mutations appear in the UI read endpoints.
    post = call(ui, ben, "chat.postMessage", channel="C0000GEN", text="api post")
    assert call(
        ui, ben, "reactions.add", channel="C0000GEN", timestamp=post["ts"], name="eyes"
    )["ok"]
    assert call(ui, ben, "pins.add", channel="C0000GEN", timestamp=post["ts"])["ok"]
    upload = ui.post(
        "/api/files.upload",
        headers={"Authorization": f"Bearer {ben}"},
        files={"file": ("notes.txt", b"hello", "text/plain")},
        data={"channels": "C0000GEN", "initial_comment": "file post"},
    ).json()
    assert upload["ok"], upload
    view = ui_get(ui, ana, "/ui/history", channel="C0000GEN")["messages"]
    by_text = {m.get("text"): m for m in view}
    assert by_text["api post"]["reactions"] == [
        {"name": "eyes", "users": ["U0000BEN"], "count": 1}
    ]
    assert by_text["api post"]["pinned_to"] == ["C0000GEN"]
    assert by_text["file post"]["files"][0]["id"] == upload["file"]["id"]

    # UI-authored post, edit and draft-send read back through the public API.
    auth = {"Authorization": f"Bearer {ana}"}
    ui_post = ui.post(
        "/api/chat.postMessage",
        headers=auth,
        json={"channel": "C0000GEN", "text": "ui post"},
    ).json()
    assert ui.post(
        "/api/chat.update",
        headers=auth,
        json={"channel": "C0000GEN", "ts": ui_post["ts"], "text": "ui post (edited)"},
    ).json()["ok"]
    assert ui.post(
        "/ui/draft",
        headers=auth,
        json={"channel": "C0000GEN", "text": "from draft", "revision": 0},
    ).json()["ok"]
    sent = ui.post(
        "/ui/draft-send",
        headers=auth,
        json={"channel": "C0000GEN", "text": "from draft", "revision": 1},
    ).json()
    assert sent["ok"], sent
    history = call(ui, ben, "conversations.history", channel="C0000GEN", limit=3)
    assert [(m["user"], m["text"]) for m in history["messages"]] == [
        ("U0000ANA", "from draft"),
        ("U0000ANA", "ui post (edited)"),
        ("U0000BEN", "file post"),
    ]
    assert history["messages"][1]["edited"]["user"] == "U0000ANA"
    assert (
        call(ui, ana, "pins.list", channel="C0000GEN")["items"][0]["message"]["ts"]
        == post["ts"]
    )


def episode(url: str) -> dict[str, Any]:
    """Run a fixed action script and return normalized observable state."""
    with TestClient(create_ui_app(url)) as client:
        created = call(client, "xoxp-ana", "conversations.create", name="incident")
        cid = created["channel"]["id"]
        call(
            client,
            "xoxp-ana",
            "conversations.invite",
            channel=cid,
            users="U0000BEN,U000BOT1",
        )
        posted = call(client, BOT, "chat.postMessage", channel=cid, text="Paging")
        call(
            client,
            "xoxp-ben",
            "reactions.add",
            channel=cid,
            timestamp=posted["ts"],
            name="eyes",
        )
        call(
            client,
            "xoxp-ben",
            "chat.postMessage",
            channel=cid,
            thread_ts=posted["ts"],
            text="On it",
        )
        call(
            client,
            "xoxp-ana",
            "chat.scheduleMessage",
            channel=cid,
            text="later",
            post_at=str(seed.CLOCK_US // 1_000_000 + 3600),
        )
        history = call(client, "xoxp-ana", "conversations.history", channel=cid)
        replies = call(
            client, "xoxp-ana", "conversations.replies", channel=cid, ts=posted["ts"]
        )
        scheduled = call(client, "xoxp-ana", "chat.scheduledMessages.list")
        listed = call(client, "xoxp-ana", "conversations.list")
        return {
            "history": history["messages"],
            "replies": replies["messages"],
            "scheduled": [
                (m["text"], m["post_at"]) for m in scheduled["scheduled_messages"]
            ],
            "channels": sorted(c["name"] for c in listed["channels"]),
            "cid": cid,
        }


def test_determinism_and_reset() -> None:
    first, second = fresh_world(prune_templates=False), None
    try:
        second = fresh_world(prune_templates=False)
        a, b = episode(first), episode(second)
        # Generated conversation ids are random; everything else is identical.
        assert a.pop("cid") != b.pop("cid")
        assert a == b and a["scheduled"] and a["history"][0]["bot_id"] == "B000OPS1"

        # Credentials minted in one world never reach another.
        engine = create_engine(first)
        try:
            with Session(engine) as session:
                session.add(Token(token="xoxp-episode-a", user_id="U0000ANA"))
                session.commit()
        finally:
            engine.dispose()
        with TestClient(create_ui_app(first)) as old:
            assert call(old, "xoxp-episode-a", "auth.test")["ok"]
        with TestClient(create_ui_app(second)) as other:
            assert call(other, "xoxp-episode-a", "auth.test")["error"] == (
                "invalid_auth"
            )

        # Reset = retire the world and clone a fresh one from the seed.
        drop_world(first)
        reset = fresh_world(prune_templates=False)
        first = reset
        with TestClient(create_ui_app(reset)) as client:
            assert call(client, "xoxp-episode-a", "auth.test")["error"] == (
                "invalid_auth"
            )
            assert (
                call(client, "xoxp-ana", "chat.scheduledMessages.list")[
                    "scheduled_messages"
                ]
                == []
            )
            names = [
                c["name"]
                for c in call(client, "xoxp-ana", "conversations.list")["channels"]
            ]
            assert "incident" not in names
            gen = call(client, "xoxp-ana", "conversations.history", channel="C0000GEN")
            assert len(gen["messages"]) == 3
        # The untouched second world keeps its own episode state.
        with TestClient(create_ui_app(second)) as other:
            names = [
                c["name"]
                for c in call(other, "xoxp-ana", "conversations.list")["channels"]
            ]
            assert "incident" in names
    finally:
        drop_world(first)
        if second is not None:
            drop_world(second)
