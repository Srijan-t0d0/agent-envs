"""search.messages/files/all access, modifiers, paging and shape."""

from typing import Any

from chatter_client import json_reply
from fastapi.testclient import TestClient

from chatter.api import create_app
from chatter.world import drop_world, fresh_world


def call(client: TestClient, user: str, method: str, **data: Any) -> dict[str, Any]:
    return json_reply(
        client.post(
            f"/api/{method}",
            headers={"Authorization": f"Bearer xoxp-{user}"},
            data=data,
        )
    )


def texts(client: TestClient, user: str, query: str, **extra: Any) -> list[str]:
    body = call(client, user, "search.messages", query=query, **extra)
    assert body["ok"], body
    return [match["text"] for match in body["messages"]["matches"]]


def test_access_never_leaks(client: TestClient) -> None:
    assert texts(client, "ana", "chess") == [
        "Anyone up for chess on Friday?"
    ]  # unjoined public
    assert texts(client, "cho", "chess") == ["Anyone up for chess on Friday?"]
    assert texts(client, "ben", "hiring") == []  # private channel
    assert texts(client, "ana", "hiring") == ["Q4 hiring plan draft is in the drive."]
    dm = call(client, "ana", "conversations.open", users="U0000BEN")["channel"]["id"]
    assert call(client, "ana", "chat.postMessage", channel=dm, text="secret dm plan")[
        "ok"
    ]
    assert texts(client, "cho", "secret") == []
    assert texts(client, "ben", "secret") == ["secret dm plan"]
    assert texts(client, "ana", "plan in:@ben") == ["secret dm plan"]
    assert texts(client, "ana", "plan in:@cho") == []
    # Deleted messages disappear from results.
    ts = call(client, "ana", "chat.postMessage", channel="C0000GEN", text="gone soon")[
        "ts"
    ]
    assert texts(client, "ana", "gone soon") == ["gone soon"]
    assert call(client, "ana", "chat.delete", channel="C0000GEN", ts=ts)["ok"]
    assert texts(client, "ana", "gone soon") == []


def test_unjoined_public_channels_searched(client: TestClient) -> None:
    # Unjoined public (incl. archived) channels are searched; private and DMs are not.
    assert texts(client, "cho", "count me") == ["Count me in."]
    assert texts(client, "dia", "chess in:#random") == [
        "Anyone up for chess on Friday?"
    ]
    assert texts(client, "cho", "retro") == ["Launch retro notes are pinned."]
    assert texts(client, "cho", "hiring") == []
    dm = call(client, "ana", "conversations.open", users="U0000BEN")["channel"]["id"]
    assert call(client, "ana", "chat.postMessage", channel=dm, text="quokka dm")["ok"]
    assert texts(client, "dia", "quokka") == []
    assert call(
        client, "cho", "conversations.create", name="cho-secret", is_private="true"
    )["ok"]
    assert texts(client, "dia", "quokka") == []


def test_other_world_isolated(client: TestClient) -> None:
    assert call(
        client, "ana", "chat.postMessage", channel="C0000GEN", text="zebra-unique"
    )["ok"]
    other = fresh_world(prune_templates=False)
    try:
        with TestClient(create_app(other)) as second:
            assert texts(second, "ana", "zebra-unique") == []
    finally:
        drop_world(other)


def test_modifiers(client: TestClient) -> None:
    assert texts(client, "ana", "back in:#engineering") == [
        "Rollback done, errors are back to normal.",
        "Rolling back now.",
    ]
    assert texts(client, "ana", "back in:<#C0000GEN>") == []
    assert texts(client, "ana", "back from:@ben") == []
    assert len(texts(client, "ana", "back from:me")) == 2
    assert texts(client, "ana", '"back to normal"') == [
        "Rollback done, errors are back to normal."
    ]
    assert texts(client, "ana", "normal back") == [
        "Rollback done, errors are back to normal."
    ]
    assert texts(client, "ana", '"normal back"') == []
    assert texts(client, "ana", "retro before:2026-01-01") == [
        "Launch retro notes are pinned."
    ]
    assert texts(client, "ana", "retro after:2026-01-01") == []
    assert texts(client, "ana", "retro on:2025-11-01") == [
        "Launch retro notes are pinned."
    ]
    assert texts(client, "ana", "retro during:2025-11") == [
        "Launch retro notes are pinned."
    ]
    assert call(
        client,
        "ana",
        "chat.postMessage",
        channel="C0000GEN",
        text="docs at https://example.test/x",
    )["ok"]
    assert texts(client, "ana", "has:link") == ["docs at https://example.test/x"]
    uploaded = client.post(
        "/api/files.upload",
        headers={"Authorization": "Bearer xoxp-ana"},
        files={"file": ("budget.csv", b"a,b\n", "text/csv")},
        data={"channels": "C0000ENG", "initial_comment": "budget attached"},
    ).json()
    assert uploaded["ok"], uploaded
    assert texts(client, "ana", "has:file") == ["budget attached"]
    files = call(client, "ana", "search.files", query="budget")
    assert [f["name"] for f in files["files"]["matches"]] == ["budget.csv"]
    assert (
        call(client, "ben", "search.files", query="budget in:#general")["files"][
            "total"
        ]
        == 0
    )
    assert call(client, "cho", "search.files", query="budget")["files"]["total"] == 0


def test_thread_reply_shape_and_errors(client: TestClient) -> None:
    body = call(client, "ana", "search.messages", query="calendar")
    assert body["ok"] and body["query"] == "calendar"
    (match,) = body["messages"]["matches"]
    assert (
        match["ts"] == "1793444520.000400" and match["thread_ts"] == "1793444400.000200"
    )
    assert (
        match["channel"]["id"] == "C0000GEN" and match["channel"]["name"] == "general"
    )
    assert match["user"] == "U0000DIA" and match["username"] == "dia"
    assert match["permalink"].endswith(
        "/archives/C0000GEN/p1793444520000400?thread_ts=1793444400.000200&cid=C0000GEN"
    )
    assert body["messages"]["paging"] == {
        "count": 20,
        "total": 1,
        "page": 1,
        "pages": 1,
    }
    assert texts(client, "ana", "calendar is:thread") == [
        "I'll update the calendar invite."
    ]
    assert call(client, "ana", "search.messages")["error"] == "no_query"
    assert call(client, "ana", "search.messages", query="  ")["error"] == "no_query"
    both = call(client, "ana", "search.all", query="rollback")
    assert both["ok"] and both["messages"]["total"] == 1 and both["files"]["total"] == 0


def test_paging_newest_first(client: TestClient) -> None:
    for n in range(5):
        assert call(
            client, "ana", "chat.postMessage", channel="C0000GEN", text=f"pagetest {n}"
        )["ok"]
    seen: list[str] = []
    for page in (1, 2, 3):
        body = call(
            client, "ana", "search.messages", query="pagetest", count=2, page=page
        )
        messages = body["messages"]
        assert messages["paging"] == {"count": 2, "total": 5, "page": page, "pages": 3}
        assert messages["pagination"]["first"] == (page - 1) * 2 + 1
        seen += [m["text"] for m in messages["matches"]]
    assert seen == [f"pagetest {n}" for n in (4, 3, 2, 1, 0)]
    oldest = texts(client, "ana", "pagetest", sort_dir="asc", count=1)
    assert oldest == ["pagetest 0"]
