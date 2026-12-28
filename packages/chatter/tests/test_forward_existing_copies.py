"""Forwarding copies preserves only intentionally shared provenance."""

import json
from typing import Any

import pytest
from chatter_client import json_reply
from fastapi.testclient import TestClient

from chatter.ui import create_ui_app


@pytest.mark.parametrize("had_reply", [False, True])
def test_quote_only_copy_flattens_frozen_snapshot(
    world_url: str, had_reply: bool
) -> None:
    ana = {"Authorization": "Bearer xoxp-ana"}
    ben = {"Authorization": "Bearer xoxp-ben"}
    source, shared, destination = "C0000ENG", "C0000GEN", "C0000RND"
    with TestClient(create_ui_app(world_url)) as client:

        def api(
            method: str, body: dict[str, Any], headers: dict[str, str] = ana
        ) -> dict[str, Any]:
            return json_reply(client.post("/api/" + method, headers=headers, json=body))

        def forward(
            channel: str,
            ts: str,
            dest: str,
            headers: dict[str, str] = ana,
            **extra: Any,
        ) -> dict[str, Any]:
            return json_reply(
                client.post(
                    "/ui/forward",
                    headers=headers,
                    json={
                        "source_channel": channel,
                        "source_ts": ts,
                        "channel": dest,
                        **extra,
                    },
                )
            )

        root = api("chat.postMessage", {"channel": source, "text": "old shared body"})[
            "ts"
        ]
        if had_reply:
            assert api(
                "chat.postMessage",
                {"channel": source, "text": "old reply", "thread_ts": root},
            )["ok"]
        first = forward(source, root, shared)
        assert first["ok"]
        snapshot = first["message"]["forward_snapshot"]
        assert snapshot["thread_ts"] == (root if had_reply else None)
        assert api(
            "chat.update", {"channel": source, "ts": root, "text": "new unshared body"}
        )["ok"]
        if not had_reply:
            assert api(
                "chat.postMessage",
                {"channel": source, "text": "new reply", "thread_ts": root},
            )["ok"]
        assert api("chat.delete", {"channel": source, "ts": root})["ok"]
        assert api("conversations.leave", {"channel": source}, ben)["ok"]
        assert not api(
            "chat.postMessage", {"channel": source, "text": "access check"}, ben
        )["ok"]
        assert not forward(source, root, destination, ben)["ok"]
        inaccessible_copy = forward(shared, first["ts"], source)
        assert inaccessible_copy["ok"]
        assert not forward(source, inaccessible_copy["ts"], destination, ben)["ok"]
        copied = forward(shared, first["ts"], destination, ben, text="")
        assert copied["ok"]
        assert copied["message"]["forward_snapshot"] == snapshot
        assert copied["message"]["text"] == ""
        assert (
            forward(shared, first["ts"], destination, ben, forward_snapshot=snapshot)[
                "error"
            ]
            == "invalid_arguments"
        )
        assert (
            forward(shared, first["ts"], destination, ben, source_context="thread")[
                "error"
            ]
            == "invalid_arguments"
        )
        rows = api("conversations.history", {"channel": destination}, ben)["messages"]
        row = next(row for row in rows if row["ts"] == copied["ts"])
        assert "forward_snapshot" not in row
        assert row["attachments"][0]["text"] == "old shared body"
        assert row["attachments"][0]["title_link"] == snapshot["permalink"]
        assert "new unshared body" not in json.dumps(row)
        assert "new reply" not in json.dumps(row)


def test_forward_comment_copy_quotes_only_wrapper(world_url: str) -> None:
    headers = {"Authorization": "Bearer xoxp-ana"}
    with TestClient(create_ui_app(world_url)) as client:

        def post(path: str, body: dict[str, Any]) -> dict[str, Any]:
            return json_reply(client.post(path, headers=headers, json=body))

        dm = post("/api/conversations.open", {"users": "U0000ANA"})["channel"]["id"]
        original = post(
            "/api/chat.postMessage", {"channel": dm, "text": "private inner body"}
        )["ts"]
        wrapper = post(
            "/ui/forward",
            {
                "source_channel": dm,
                "source_ts": original,
                "channel": "C0000GEN",
                "text": "outer comment",
            },
        )
        assert wrapper["ok"]
        nested = post(
            "/ui/forward",
            {
                "source_channel": "C0000GEN",
                "source_ts": wrapper["ts"],
                "channel": "C0000ENG",
                "text": "new comment",
            },
        )
        assert nested["ok"]
        snapshot = nested["message"]["forward_snapshot"]
        assert snapshot["text"] == "outer comment"
        assert snapshot["channel"] == "C0000GEN" and snapshot["ts"] == wrapper["ts"]
        assert snapshot["label"] == "general"
        assert (
            snapshot["permalink"]
            == f"https://chatter.test/archives/C0000GEN/p{wrapper['ts'].replace('.', '')}"
        )
        assert "private inner body" not in json.dumps(nested)
        assert "forward_snapshot" not in snapshot
        public = post("/api/conversations.history", {"channel": "C0000ENG"})["messages"]
        row = next(row for row in public if row["ts"] == nested["ts"])
        assert "forward_snapshot" not in row and len(row["attachments"]) == 1
        assert row["attachments"][0]["text"] == "outer comment"
        assert "private inner body" not in json.dumps(row)

        blocks = [
            {
                "type": "rich_text",
                "elements": [
                    {
                        "type": "rich_text_section",
                        "elements": [{"type": "text", "text": "outer rich"}],
                    }
                ],
            }
        ]
        rich_wrapper = post(
            "/ui/forward",
            {
                "source_channel": dm,
                "source_ts": original,
                "channel": "C0000GEN",
                "text": "",
                "blocks": blocks,
            },
        )
        rich_copy = post(
            "/ui/forward",
            {
                "source_channel": "C0000GEN",
                "source_ts": rich_wrapper["ts"],
                "channel": "C0000ENG",
            },
        )
        assert rich_copy["ok"]
        assert rich_copy["message"]["forward_snapshot"]["blocks"] == blocks
        assert rich_copy["message"]["forward_snapshot"]["channel"] == "C0000GEN"
        assert "private inner body" not in json.dumps(rich_copy)
