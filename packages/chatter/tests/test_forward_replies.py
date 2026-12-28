"""Forwarding actual replies retains child identity and parent context."""

import json
from typing import Any

import pytest
from chatter_client import json_reply
from fastapi.testclient import TestClient

from chatter.ui import create_ui_app


@pytest.mark.parametrize("dm", [False, True])
def test_forward_reply_and_frozen_snapshot(world_url: str, dm: bool) -> None:
    ana = {"Authorization": "Bearer xoxp-ana"}
    ben = {"Authorization": "Bearer xoxp-ben"}
    cho = {"Authorization": "Bearer xoxp-cho"}
    with TestClient(create_ui_app(world_url)) as client:

        def api(
            method: str, body: dict[str, Any], headers: dict[str, str] = ana
        ) -> dict[str, Any]:
            return json_reply(client.post("/api/" + method, headers=headers, json=body))

        def forward(
            source: str, ts: str, dest: str, headers: dict[str, str] = ana, **extra: Any
        ) -> dict[str, Any]:
            return json_reply(
                client.post(
                    "/ui/forward",
                    headers=headers,
                    json={
                        "source_channel": source,
                        "source_ts": ts,
                        "channel": dest,
                        **extra,
                    },
                )
            )

        source = (
            api("conversations.open", {"users": "U0000ANA"})["channel"]["id"]
            if dm
            else "C0000ENG"
        )
        author = ana if dm else ben
        author_id = "U0000ANA" if dm else "U0000BEN"
        parent = api("chat.postMessage", {"channel": source, "text": "parent secret"})[
            "ts"
        ]
        blocks = [
            {
                "type": "rich_text",
                "elements": [
                    {
                        "type": "rich_text_section",
                        "elements": [{"type": "text", "text": "child body"}],
                    }
                ],
            }
        ]
        child = api(
            "chat.postMessage",
            {
                "channel": source,
                "thread_ts": parent,
                "text": "child body",
                "blocks": blocks,
            },
            author,
        )["ts"]
        assert api("chat.delete", {"channel": source, "ts": parent})["ok"]
        denied = forward(source, child, "C0000GEN", cho)
        assert not denied["ok"]
        assert not forward(source, child, "C0000OLD")["ok"]
        posted = forward(source, child, "C0000GEN")
        assert posted["ok"]
        quote = posted["message"]["forward_snapshot"]
        permalink = f"https://chatter.test/archives/{source}/p{child.replace('.', '')}?thread_ts={parent}&cid={source}"
        assert (
            quote["channel"] == source
            and quote["ts"] == child
            and quote["thread_ts"] == parent
        )
        assert (
            quote["user"] == author_id
            and quote["text"] == "child body"
            and quote["blocks"] == blocks
        )
        assert quote["author_name"] == ("ana" if dm else "ben")
        assert quote["permalink"] == permalink
        assert quote["label"] == ("Direct Message" if dm else "engineering")
        assert "parent secret" not in json.dumps(posted)
        private_replies = client.get(
            "/ui/replies", headers=ana, params={"channel": source, "ts": child}
        ).json()
        assert private_replies["ok"] and private_replies["messages"][0]["deleted"]
        public = api("conversations.history", {"channel": "C0000GEN"}, cho)["messages"]
        row = next(row for row in public if row["ts"] == posted["ts"])
        assert (
            "forward_snapshot" not in row
            and row["attachments"][0]["title_link"] == permalink
        )
        assert row["attachments"][0]["text"] == "child body"
        assert api(
            "chat.update",
            {"channel": source, "ts": child, "text": "edited child"},
            author,
        )["ok"]
        assert api("chat.delete", {"channel": source, "ts": child}, author)["ok"]
        assert not forward(source, child, "C0000GEN")["ok"]
        if not dm:
            assert api("conversations.leave", {"channel": source}, ben)["ok"]
        actor = cho if dm else ben
        assert not api(
            "chat.postMessage", {"channel": source, "text": "access check"}, actor
        )["ok"]
        inaccessible = forward("C0000GEN", posted["ts"], "C0000ENG")
        assert inaccessible["ok"]
        assert not forward("C0000ENG", inaccessible["ts"], "C0000RND", actor)["ok"]
        flattened = forward("C0000GEN", posted["ts"], "C0000RND", actor)
        assert flattened["ok"] and flattened["message"]["forward_snapshot"] == quote
        bodyful = forward("C0000GEN", posted["ts"], "C0000GEN", ana, text="outer")
        assert bodyful["ok"]
        bodyful_again = forward("C0000GEN", bodyful["ts"], "C0000ENG")
        assert bodyful_again["ok"]
        outer = bodyful_again["message"]["forward_snapshot"]
        assert (
            outer["text"] == "outer"
            and outer["ts"] == bodyful["ts"]
            and outer["thread_ts"] is None
        )
        assert "child body" not in json.dumps(bodyful_again)


def test_forward_rejects_subtype_and_actual_copy_acl(world_url: str) -> None:
    ana = {"Authorization": "Bearer xoxp-ana"}
    cho = {"Authorization": "Bearer xoxp-cho"}
    with TestClient(create_ui_app(world_url)) as client:

        def post(
            path: str, body: dict[str, Any], headers: dict[str, str] = ana
        ) -> dict[str, Any]:
            return json_reply(client.post(path, headers=headers, json=body))

        assert post(
            "/api/conversations.setTopic", {"channel": "C0000ENG", "topic": "metadata"}
        )["ok"]
        history = post("/api/conversations.history", {"channel": "C0000ENG"})[
            "messages"
        ]
        event = next(m for m in history if m.get("subtype") == "channel_topic")
        result = post(
            "/ui/forward",
            {
                "source_channel": "C0000ENG",
                "source_ts": event["ts"],
                "channel": "C0000GEN",
            },
        )
        assert result["error"] == "message_not_found"
        result = post(
            "/ui/forward",
            {
                "source_channel": "C0000ENG",
                "source_ts": event["ts"],
                "channel": "C0000GEN",
            },
            cho,
        )
        assert not result["ok"]
