"""Only authors edit and delete their messages; archived channels refuse both."""

from typing import Any

from fastapi.testclient import TestClient
from sqlmodel import Session, create_engine

from chatter.models import Message


def call(
    client: TestClient, method: str, token: str = "xoxp-ana", **args: Any
) -> dict[str, Any]:
    response = client.post(
        f"/api/{method}", headers={"Authorization": f"Bearer {token}"}, json=args
    )
    assert response.status_code == 200
    body: dict[str, Any] = response.json()
    return body


RICH = [
    {
        "type": "rich_text",
        "elements": [
            {
                "type": "rich_text_section",
                "elements": [
                    {"type": "text", "text": "plain "},
                    {"type": "text", "text": "bold", "style": {"bold": True}},
                ],
            }
        ],
    }
]


def row(world_url: str, channel: str, ts: str) -> Message:
    engine = create_engine(world_url)
    try:
        with Session(engine) as session:
            found = session.get(Message, (channel, int(ts.replace(".", ""))))
            assert found is not None
            session.expunge(found)
            return found
    finally:
        engine.dispose()


def test_rich_edit_round_trip_and_plain_clear(
    client: TestClient, world_url: str
) -> None:
    channel = "C0000GEN"
    ts = call(client, "chat.postMessage", channel=channel, text="before")["ts"]
    # Same shape the browser sends for a rich edit.
    rich = call(client, "chat.update", channel=channel, ts=ts, blocks=RICH)
    assert rich["ok"] and rich["text"] == "plain *bold*"
    assert rich["message"]["blocks"] == RICH and "edited" in rich["message"]
    history = call(client, "conversations.history", channel=channel)["messages"]
    assert next(m for m in history if m["ts"] == ts)["blocks"] == RICH
    # Same shape the browser sends for a plain edit: text with cleared blocks.
    plain = call(client, "chat.update", channel=channel, ts=ts, text="after", blocks=[])
    assert plain["ok"] and plain["text"] == "after"
    stored = row(world_url, channel, ts)
    # SPEC: explicit `blocks: []` removes formatting (stored empty, rendered as text).
    assert stored.text == "after" and not stored.blocks
    assert stored.edited_ts is not None and stored.edited_ts > stored.ts
    # Other authors cannot rewrite a rich message, and nothing changes.
    assert (
        call(client, "chat.update", "xoxp-ben", channel=channel, ts=ts, blocks=RICH)[
            "error"
        ]
        == "cant_update_message"
    )
    assert row(world_url, channel, ts).text == "after"


def test_archived_and_deleted_targets_reject_without_writes(
    client: TestClient, world_url: str
) -> None:
    channel = "C0000LDS"  # #general cannot be archived.
    ts = call(client, "chat.postMessage", channel=channel, blocks=RICH)["ts"]
    before = row(world_url, channel, ts)
    assert call(client, "conversations.archive", channel=channel)["ok"]
    try:
        for method, args in (
            ("chat.update", {"text": "blocked"}),
            ("chat.delete", {}),
        ):
            assert (
                call(client, method, channel=channel, ts=ts, **args)["error"]
                == "is_inactive"
            )
        after = row(world_url, channel, ts)
        assert (after.text, after.blocks, after.deleted, after.edited_ts) == (
            before.text,
            before.blocks,
            False,
            None,
        )
    finally:
        assert call(client, "conversations.unarchive", channel=channel)["ok"]
    assert call(client, "chat.delete", channel=channel, ts=ts)["ok"]
    # A stale client editing or deleting again cannot restore content.
    edits: list[tuple[str, dict[str, Any]]] = [
        ("chat.update", {"blocks": RICH}),
        ("chat.delete", {}),
    ]
    for method, edit in edits:
        assert (
            call(client, method, channel=channel, ts=ts, **edit)["error"]
            == "message_not_found"
        )
    gone = row(world_url, channel, ts)
    assert gone.deleted and gone.text == "" and gone.blocks is None
    assert ts not in [
        m["ts"]
        for m in call(client, "conversations.history", channel=channel)["messages"]
    ]
