"""Stage A forwarding contracts; database tests require a freshly primed world."""

from fastapi.testclient import TestClient

from chatter.forwarding import (
    append_link,
    body_contains_canonical_link,
    sync_existing_link_body,
)
from chatter.ui import create_ui_app


def test_link_body_helpers() -> None:
    url = "https://chatter.test/archives/C1/p123"
    link = {
        "permalink": url,
        "label": "Ana in #general",
        "preview": {"text": "frozen"},
        "preview_enabled": True,
    }
    text, blocks = append_link("comment", None, link)
    assert body_contains_canonical_link(text, blocks, url)
    assert not body_contains_canonical_link(url + "4", None, url)
    assert len(append_link(text, blocks, link)[1]) == len(blocks)
    disabled = sync_existing_link_body(link, text, blocks, remove_link_preview=True)
    assert (
        disabled is not None
        and disabled["preview"] is None
        and not disabled["preview_enabled"]
    )
    assert link["preview"] == {"text": "frozen"}
    assert sync_existing_link_body(disabled, "comment", None) is None


def test_private_origin_projection_and_frozen_body(world_url: str) -> None:
    ana = {"Authorization": "Bearer xoxp-ana"}
    ben = {"Authorization": "Bearer xoxp-ben"}
    with TestClient(create_ui_app(world_url)) as client:

        def api(method, body, headers=ana):
            return client.post("/api/" + method, json=body, headers=headers).json()

        created = api(
            "conversations.create", {"name": "stage-a-secret", "is_private": True}
        )
        assert created["ok"]
        source = created["channel"]["id"]
        original = api("chat.postMessage", {"channel": source, "text": "frozen"})["ts"]
        forwarded = client.post(
            "/ui/forward",
            headers=ana,
            json={
                "source_channel": source,
                "source_ts": original,
                "channel": "C0000GEN",
            },
        ).json()
        assert forwarded["ok"]
        ts = forwarded["ts"]
        original_quote = forwarded["message"]["forward_snapshot"]
        assert original_quote["is_private"]
        assert api(
            "chat.update", {"channel": source, "ts": original, "text": "new secret"}
        )["ok"]
        assert api("chat.delete", {"channel": source, "ts": original})["ok"]
        for headers, deleted, label in (
            (ana, True, "stage-a-secret"),
            (ben, False, "Private channel"),
        ):
            rows = client.get(
                "/ui/history", headers=headers, params={"channel": "C0000GEN"}
            ).json()["messages"]
            quote = next(row for row in rows if row["ts"] == ts)["forward_snapshot"]
            assert quote["text"] == "frozen" and quote["origin_deleted"] is deleted
            assert quote["author_name"] == original_quote["author_name"]
            assert quote["user"] == original_quote["user"]
            assert quote["label"] == label
        public = api("conversations.history", {"channel": "C0000GEN"}, ben)["messages"]
        row = next(row for row in public if row["ts"] == ts)
        assert "forward_snapshot" not in row and "message_link" not in row
        assert row["attachments"][0]["title"] == "Private channel"
        assert "stage-a-secret" not in str(row)


def test_forward_to_joined_private_and_existing_self_im(world_url: str) -> None:
    headers = {"Authorization": "Bearer xoxp-ana"}
    with TestClient(create_ui_app(world_url)) as client:

        def api(method, body):
            return client.post("/api/" + method, json=body, headers=headers).json()

        private = api(
            "conversations.create", {"name": "forward-dest-private", "is_private": True}
        )["channel"]["id"]
        im = api("conversations.open", {"users": "U0000ANA"})["channel"]["id"]
        source = api("chat.postMessage", {"channel": "C0000GEN", "text": "source"})[
            "ts"
        ]
        for destination in (private, im):
            result = client.post(
                "/ui/forward",
                headers=headers,
                json={
                    "source_channel": "C0000GEN",
                    "source_ts": source,
                    "channel": destination,
                },
            ).json()
            assert result["ok"] and result["channel"] == destination
            assert result["message"]["forward_snapshot"]["text"] == "source"
