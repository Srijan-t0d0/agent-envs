"""V2-13: every supported rich form survives draft -> send -> read -> edit -> reload."""

import copy
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from chatter.ui import create_ui_app

AUTH = {"Authorization": "Bearer xoxp-ana"}


@pytest.fixture
def client(world_url: str) -> Iterator[TestClient]:
    with TestClient(create_ui_app(world_url)) as ui_client:
        yield ui_client


def section(*elements: dict[str, Any]) -> dict[str, Any]:
    return {"type": "rich_text_section", "elements": list(elements)}


ALL_FORMS: list[dict[str, Any]] = [
    {"type": "header", "level": 2, "text": {"type": "plain_text", "text": "Plan"}},
    {
        "type": "rich_text",
        "elements": [
            section(
                {"type": "text", "text": "b", "style": {"bold": True}},
                {"type": "text", "text": "i", "style": {"italic": True}},
                {"type": "text", "text": "s", "style": {"strike": True}},
                {"type": "text", "text": "c", "style": {"code": True}},
                {"type": "text", "text": "u", "style": {"underline": True}},
                {"type": "link", "url": "https://example.test/a?b=1", "text": "site"},
                {"type": "link", "url": "mailto:ben@example.test"},
                {"type": "user", "user_id": "U0000BEN"},
                {"type": "channel", "channel_id": "C0000GEN"},
                {"type": "emoji", "name": "tada", "unicode": "1f389"},
            ),
            {
                "type": "rich_text_list",
                "style": "bullet",
                "elements": [section({"type": "text", "text": "one"})],
            },
            {
                "type": "rich_text_list",
                "style": "ordered",
                "indent": 1,
                "elements": [section({"type": "text", "text": "two"})],
            },
            {"type": "rich_text_quote", "elements": [{"type": "text", "text": "q"}]},
            {
                "type": "rich_text_preformatted",
                "elements": [{"type": "text", "text": "x = 1\ny"}],
            },
        ],
    },
    {"type": "divider"},
]


def ui(client: TestClient, path: str, **body: Any) -> dict[str, Any]:
    response = client.post(path, headers=AUTH, json=body)
    assert response.status_code == 200
    result: dict[str, Any] = response.json()
    assert result["ok"], result
    return result


def api(client: TestClient, method: str, **args: Any) -> dict[str, Any]:
    return ui(client, f"/api/{method}", **args)


def reload(client: TestClient, channel: str, ts: str, thread: str) -> dict[str, Any]:
    path, query = (
        ("/ui/replies", {"channel": channel, "ts": thread})
        if thread
        else ("/ui/history", {"channel": channel})
    )
    body = client.get(path, headers=AUTH, params=query).json()
    assert body["ok"], body
    return next(m for m in body["messages"] if m["ts"] == ts)


@pytest.mark.parametrize("where", ["channel", "dm", "thread"])
def test_all_rich_forms_round_trip(client: TestClient, where: str) -> None:
    channel = "C0000GEN"
    thread = ""
    if where == "dm":
        channel = api(client, "conversations.open", users="U0000BEN")["channel"]["id"]
    if where == "thread":
        thread = api(client, "chat.postMessage", channel=channel, text="root")["ts"]
    blocks = copy.deepcopy(ALL_FORMS)
    author = "b i s c u site mailto:ben@example.test @ben #general 🎉"
    saved = ui(
        client,
        "/ui/draft",
        channel=channel,
        thread_ts=thread,
        text=author,
        blocks=blocks,
        revision=0,
    )["draft"]
    assert saved["blocks"] == blocks and saved["text"] == author
    sent = ui(
        client,
        "/ui/draft-send",
        channel=channel,
        text=author,
        revision=saved["revision"],
        blocks=blocks,
        **({"thread_ts": thread} if thread else {}),
    )
    assert sent["draft"]["blocks"] is None and sent["draft"]["text"] == ""
    ts = sent["message"]["ts"]
    assert sent["message"]["blocks"] == blocks
    # Public text is the generated fallback, with safe link and token markup.
    assert "<https://example.test/a?b=1|site>" in sent["message"]["text"]
    assert (
        "<@U0000BEN>" in sent["message"]["text"] and ":tada:" in sent["message"]["text"]
    )
    assert reload(client, channel, ts, thread)["blocks"] == blocks

    edited = copy.deepcopy(blocks)
    edited[1]["elements"][0]["elements"][0] = {
        "type": "text",
        "text": "B2",
        "style": {"bold": True, "italic": True},
    }
    edited[1]["elements"].append(
        {
            "type": "rich_text_quote",
            "elements": [{"type": "link", "url": "http://example.test/"}],
        }
    )
    update = api(client, "chat.update", channel=channel, ts=ts, blocks=edited)
    assert update["message"]["blocks"] == edited and "edited" in update["message"]
    after = reload(client, channel, ts, thread)
    assert after["blocks"] == edited and "edited" in after

    # Clearing formatting via a plain edit drops the blocks.
    api(client, "chat.update", channel=channel, ts=ts, text="plain now", blocks=[])
    plain = reload(client, channel, ts, thread)
    assert plain["text"] == "plain now" and plain.get("blocks") in (None, [])


@pytest.mark.parametrize(
    "url",
    [
        "javascript:alert(1)",
        "data:text/html,x",
        "https://exa mple.test",
        "ftp://x.test",
    ],
)
def test_unsafe_link_rejected_on_send_and_edit(client: TestClient, url: str) -> None:
    bad = [{"type": "rich_text", "elements": [section({"type": "link", "url": url})]}]
    ts = api(client, "chat.postMessage", channel="C0000GEN", text="ok")["ts"]
    for method, args in (
        ("chat.postMessage", {"channel": "C0000GEN", "blocks": bad}),
        ("chat.update", {"channel": "C0000GEN", "ts": ts, "blocks": bad}),
    ):
        response = client.post(f"/api/{method}", headers=AUTH, json=args).json()
        assert response == {"ok": False, "error": "invalid_blocks"} or (
            not response["ok"] and response["error"] == "invalid_blocks"
        )


def test_styled_code_block_fallback_has_no_nested_markers(client: TestClient) -> None:
    blocks = [
        {
            "type": "rich_text",
            "elements": [
                {
                    "type": "rich_text_preformatted",
                    "elements": [
                        {"type": "text", "text": "a "},
                        {
                            "type": "text",
                            "text": "b",
                            "style": {"code": True, "bold": True},
                        },
                    ],
                }
            ],
        }
    ]
    sent = api(client, "chat.postMessage", channel="C0000GEN", blocks=blocks)
    assert (
        sent["message"]["text"] == "```a b```" and sent["message"]["blocks"] == blocks
    )


def test_broadcast_mentions_round_trip(client: TestClient) -> None:
    blocks = [
        {
            "type": "rich_text",
            "elements": [
                section(
                    {"type": "broadcast", "range": "channel"},
                    {"type": "text", "text": " heads up "},
                    {"type": "broadcast", "range": "here"},
                    {"type": "broadcast", "range": "everyone"},
                )
            ],
        }
    ]
    sent = api(client, "chat.postMessage", channel="C0000GEN", blocks=blocks)
    assert sent["message"]["blocks"] == blocks
    assert sent["message"]["text"] == "<!channel> heads up <!here><!everyone>"
    assert reload(client, "C0000GEN", sent["ts"], "")["blocks"] == blocks
    bad = [
        {
            "type": "rich_text",
            "elements": [section({"type": "broadcast", "range": "all"})],
        }
    ]
    response = client.post(
        "/api/chat.postMessage",
        headers=AUTH,
        json={"channel": "C0000GEN", "blocks": bad},
    ).json()
    assert not response["ok"] and response["error"] == "invalid_blocks"
