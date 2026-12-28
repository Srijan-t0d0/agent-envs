"""Search filters is:saved, is:pinned, -is:bot, is:member and with:."""

from typing import Any

from chatter_client import json_reply
from fastapi.testclient import TestClient


def call(client: TestClient, user: str, method: str, **data: Any) -> dict[str, Any]:
    token = "xoxb-opsbot" if user == "opsbot" else f"xoxp-{user}"
    return json_reply(
        client.post(
            f"/api/{method}", headers={"Authorization": f"Bearer {token}"}, data=data
        )
    )


def texts(client: TestClient, user: str, query: str) -> list[str]:
    body = call(client, user, "search.messages", query=query)
    assert body["ok"], body
    return [match["text"] for match in body["messages"]["matches"]]


def post(client: TestClient, user: str, channel: str, text: str, **extra: Any) -> str:
    body = call(client, user, "chat.postMessage", channel=channel, text=text, **extra)
    assert body["ok"], body
    ts: str = body["ts"]
    return ts


def test_saved_and_pinned(client: TestClient) -> None:
    keep = post(client, "ana", "C0000GEN", "kiwi keep")
    post(client, "ana", "C0000GEN", "kiwi other")
    assert call(client, "ana", "stars.add", channel="C0000GEN", timestamp=keep)["ok"]
    assert texts(client, "ana", "kiwi is:saved") == ["kiwi keep"]
    assert texts(client, "ben", "kiwi is:saved") == []  # saved is personal
    assert texts(client, "ana", "kiwi is:todo") == []
    assert call(client, "ben", "pins.add", channel="C0000GEN", timestamp=keep)["ok"]
    assert texts(client, "ben", "kiwi is:pinned") == ["kiwi keep"]


def test_exclude_bots_and_only_member(client: TestClient) -> None:
    post(client, "ana", "C0000GEN", "mango human")
    post(client, "opsbot", "C0000GEN", "mango bot")
    assert sorted(texts(client, "ana", "mango")) == ["mango bot", "mango human"]
    assert texts(client, "ana", "mango -is:bot") == ["mango human"]
    # ana has not joined #random: chess is found, but not with is:member.
    assert texts(client, "ana", "chess") == ["Anyone up for chess on Friday?"]
    assert texts(client, "ana", "chess is:member") == []


def test_with_person(client: TestClient) -> None:
    dm = call(client, "ana", "conversations.open", users="U0000BEN")["channel"]["id"]
    post(client, "ana", dm, "papaya dm")
    root = post(client, "ana", "C0000GEN", "papaya root")
    post(client, "cho", "C0000GEN", "papaya reply", thread_ts=root)
    post(client, "ana", "C0000GEN", "papaya alone")
    assert texts(client, "ana", "papaya with:@ben") == ["papaya dm"]
    assert sorted(texts(client, "ana", "papaya with:@cho")) == [
        "papaya reply",
        "papaya root",
    ]
    assert texts(client, "ana", "papaya with:@nobody") == []
