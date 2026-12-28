"""Forward snapshots are shared deliberately and independent of their source."""

import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from typing import Any

import pytest
from chatter_client import json_reply
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlmodel import Session, create_engine, select

from chatter.models import Channel, Message, User
from chatter.ui import create_ui_app


def test_forward_snapshot_lifecycle(world_url: str) -> None:
    with TestClient(create_ui_app(world_url)) as client:
        ana = {"Authorization": "Bearer xoxp-ana"}
        ben = {"Authorization": "Bearer xoxp-ben"}

        def api(
            method: str, body: dict[str, Any], headers: dict[str, str] = ana
        ) -> dict[str, Any]:
            return json_reply(client.post("/api/" + method, json=body, headers=headers))

        def forward(
            body: dict[str, Any], headers: dict[str, str] = ana
        ) -> dict[str, Any]:
            return json_reply(client.post("/ui/forward", json=body, headers=headers))

        dm = api("conversations.open", {"users": "U0000ANA"})["channel"]["id"]
        original = api("chat.postMessage", {"channel": dm, "text": "original"})["ts"]
        request = {"source_channel": dm, "source_ts": original, "channel": "C0000GEN"}
        assert client.post("/ui/forward", json=request).status_code == 401
        assert not forward({**request, "forward_snapshot": {}})["ok"]
        assert not forward(request, ben)["ok"]
        posted = forward(request)
        assert posted["ok"]
        ts = posted["ts"]
        quote = posted["message"]["forward_snapshot"]
        assert quote["text"] == "original" and quote["label"] == "Direct Message"
        assert quote["thread_ts"] is None
        assert set(quote) == {
            "channel",
            "ts",
            "thread_ts",
            "user",
            "author_name",
            "text",
            "blocks",
            "kind",
            "label",
            "permalink",
            "is_private",
            "origin_deleted",
        }
        assert (
            quote["permalink"]
            == f"https://chatter.test/archives/{dm}/p{original.replace('.', '')}"
        )
        assert not api("conversations.history", {"channel": dm}, ben)["ok"]
        public = api("conversations.history", {"channel": "C0000GEN"}, ben)
        row = next(m for m in public["messages"] if m["ts"] == ts)
        assert "forward_snapshot" not in row
        assert row["attachments"][0]["text"] == "original"
        private = client.get(
            "/ui/history", params={"channel": "C0000GEN"}, headers=ben
        ).json()
        assert (
            next(m for m in private["messages"] if m["ts"] == ts)["forward_snapshot"]
            == quote
        )
        assert api("chat.update", {"channel": dm, "ts": original, "text": "changed"})[
            "ok"
        ]
        assert api("chat.delete", {"channel": dm, "ts": original})["ok"]
        assert not forward(request)["ok"]
        assert api("chat.update", {"channel": "C0000GEN", "ts": ts, "text": "note"})[
            "ok"
        ]
        updated = api("chat.update", {"channel": "C0000GEN", "ts": ts, "text": ""})
        assert (
            updated["ok"] and updated["message"]["attachments"][0]["text"] == "original"
        )
        assert not api(
            "chat.update",
            {"channel": "C0000GEN", "ts": ts, "text": "", "attachments": []},
        )["ok"]
        removed = api(
            "chat.update",
            {"channel": "C0000GEN", "ts": ts, "text": "kept", "attachments": []},
        )
        assert removed["ok"] and removed["message"]["attachments"] == []
        assert not api(
            "chat.update",
            {"channel": "C0000GEN", "ts": ts, "text": "", "attachments": []},
        )["ok"]
        assert not api(
            "chat.postMessage", {"channel": "C0000GEN", "text": "", "allow_empty": True}
        )["ok"]
        assert not api(
            "chat.postMessage",
            {"channel": "C0000GEN", "text": "", "forward_snapshot": quote},
        )["ok"]
        assert not api(
            "chat.postMessage", {"channel": "C0000GEN", "text": "x", "attachments": []}
        )["ok"]
        assert not api(
            "chat.update",
            {"channel": "C0000GEN", "ts": ts, "text": "x", "forward_snapshot": quote},
        )["ok"]


def test_forward_freezes_live_root_thread_context(world_url: str) -> None:
    ana = {"Authorization": "Bearer xoxp-ana"}
    ben = {"Authorization": "Bearer xoxp-ben"}
    cho = {"Authorization": "Bearer xoxp-cho"}
    source, dest = "C0000ENG", "C0000GEN"
    with TestClient(create_ui_app(world_url)) as client:

        def api(
            method: str, body: dict[str, Any], headers: dict[str, str] = ana
        ) -> dict[str, Any]:
            return json_reply(client.post("/api/" + method, headers=headers, json=body))

        def forward(root: str, **extra: Any) -> dict[str, Any]:
            return json_reply(
                client.post(
                    "/ui/forward",
                    headers=ana,
                    json={
                        "source_channel": source,
                        "source_ts": root,
                        "channel": dest,
                        **extra,
                    },
                )
            )

        root = api("chat.postMessage", {"channel": source, "text": "shared root"})["ts"]
        api("chat.postMessage", {"channel": source, "text": "unrelated source secret"})
        before = forward(root)
        assert before["ok"]
        bare = f"https://chatter.test/archives/{source}/p{root.replace('.', '')}"
        assert before["message"]["forward_snapshot"]["thread_ts"] is None
        assert before["message"]["forward_snapshot"]["permalink"] == bare
        reply = api(
            "chat.postMessage",
            {"channel": source, "text": "private child secret", "thread_ts": root},
            ben,
        )["ts"]
        with_reply = forward(root)
        assert with_reply["ok"]
        snapshot = with_reply["message"]["forward_snapshot"]
        permalink = f"{bare}?thread_ts={root}&cid={source}"
        assert snapshot["thread_ts"] == root and snapshot["permalink"] == permalink
        assert snapshot["text"] == "shared root"
        promoted = client.get(
            "/ui/history", params={"channel": dest}, headers=cho
        ).json()["messages"]
        old_quote = next(row for row in promoted if row["ts"] == before["ts"])[
            "forward_snapshot"
        ]
        assert old_quote["thread_ts"] is None and old_quote["permalink"] == bare
        assert forward(root, thread_ts=root)["error"] == "invalid_arguments"
        assert forward(root, source_context="thread")["error"] == "invalid_arguments"
        assert not api(
            "chat.postMessage", {"channel": source, "text": "access check"}, cho
        )["ok"]
        assert api("chat.delete", {"channel": source, "ts": reply}, ben)["ok"]
        after_delete = forward(root)
        assert after_delete["message"]["forward_snapshot"]["thread_ts"] is None
        assert after_delete["message"]["forward_snapshot"]["permalink"] == bare
        history = client.get(
            "/ui/history", params={"channel": dest}, headers=cho
        ).json()["messages"]
        rows = {m["ts"]: m for m in history}
        assert rows[before["ts"]]["forward_snapshot"]["thread_ts"] is None
        assert rows[before["ts"]]["forward_snapshot"]["permalink"] == bare
        assert rows[with_reply["ts"]]["forward_snapshot"] == snapshot
        public = api("conversations.history", {"channel": dest}, cho)["messages"]
        public_copy = next(row for row in public if row["ts"] == with_reply["ts"])
        assert "forward_snapshot" not in public_copy
        assert public_copy["attachments"][0]["title_link"] == permalink
        for secret in ("unrelated source secret", "private child secret", "U0000BEN"):
            assert secret not in json.dumps(public_copy)
            assert secret not in json.dumps(rows[with_reply["ts"]])

        live = api(
            "chat.postMessage",
            {"channel": source, "text": "another child", "thread_ts": root},
            ben,
        )
        assert live["ok"]
        assert api("conversations.archive", {"channel": source})["ok"]
        archived_copy = forward(root)
        assert archived_copy["ok"]
        assert archived_copy["message"]["forward_snapshot"]["thread_ts"] == root
        assert archived_copy["message"]["forward_snapshot"]["permalink"] == permalink


def test_forward_update_blocks_without_text(world_url: str) -> None:
    headers = {"Authorization": "Bearer xoxp-ana"}
    with TestClient(create_ui_app(world_url)) as client:

        def post(path: str, body: dict[str, Any]) -> dict[str, Any]:
            return json_reply(client.post(path, headers=headers, json=body))

        source = {
            "source_channel": "C0000ENG",
            "source_ts": "1793446800.000400",
            "channel": "C0000GEN",
        }
        ts = post("/ui/forward", {**source, "text": "comment"})["ts"]
        target = {"channel": "C0000GEN", "ts": ts}
        assert post("/api/chat.update", target)["error"] == "no_text"
        result = post("/api/chat.update", {**target, "blocks": []})
        assert result["ok"] and result["message"]["text"] == "comment"
        assert result["message"]["attachments"]
        result = post("/api/chat.update", {**target, "blocks": [], "attachments": []})
        assert result["ok"] and result["message"]["text"] == "comment"
        assert result["message"]["attachments"] == []

        ts = post("/ui/forward", source)["ts"]
        target["ts"] = ts
        assert post("/api/chat.update", target)["error"] == "no_text"
        result = post("/api/chat.update", {**target, "blocks": []})
        assert result["ok"] and result["message"]["text"] == ""
        assert result["message"]["attachments"]
        assert (
            post("/api/chat.update", {**target, "blocks": [], "attachments": []})[
                "error"
            ]
            == "no_text"
        )


def test_forward_rejects_unsupported_and_projects_tombstone(world_url: str) -> None:
    with TestClient(create_ui_app(world_url)) as client:
        headers = {"Authorization": "Bearer xoxp-ana"}

        def api(method: str, body: dict[str, Any]) -> dict[str, Any]:
            return json_reply(client.post("/api/" + method, json=body, headers=headers))

        def forward(**body: Any) -> dict[str, Any]:
            return json_reply(client.post("/ui/forward", json=body, headers=headers))

        source_blocks = [
            {
                "type": "rich_text",
                "elements": [
                    {
                        "type": "rich_text_section",
                        "elements": [{"type": "text", "text": "root"}],
                    }
                ],
            }
        ]
        root = api(
            "chat.postMessage",
            {"channel": "C0000ENG", "text": "root", "blocks": source_blocks},
        )["ts"]
        reply = api(
            "chat.postMessage",
            {"channel": "C0000ENG", "text": "reply", "thread_ts": root},
        )["ts"]
        base = {"source_channel": "C0000ENG", "source_ts": root, "channel": "C0000GEN"}
        before = len(api("conversations.history", {"channel": "C0000GEN"})["messages"])
        for invalid in [
            {**base, "channel": "C0000OLD"},
            {**base, "source_channel": "C0000LDS"},
            {**base, "channel": "C0000RND"},
            {**base, "source_ts": "bad"},
            {**base, "author_name": "forged"},
        ]:
            assert not forward(**invalid)["ok"]
        for field in ("source_channel", "channel"):
            response = client.post(
                "/ui/forward",
                headers={**headers, "Content-Type": "application/json"},
                content=json.dumps({**base, field: "\ud800"}),
            )
            assert response.json() == {"ok": False, "error": "invalid_arguments"}
        assert (
            len(api("conversations.history", {"channel": "C0000GEN"})["messages"])
            == before
        )
        assert forward(**{**base, "source_ts": reply})["ok"]
        blocks = [
            {
                "type": "rich_text",
                "elements": [
                    {
                        "type": "rich_text_section",
                        "elements": [{"type": "text", "text": "rich comment"}],
                    }
                ],
            }
        ]
        posted = forward(**base, blocks=blocks)
        assert (
            posted["ok"]
            and posted["message"]["forward_snapshot"]["label"] == "engineering"
        )
        assert posted["message"]["blocks"] == blocks
        assert posted["message"]["forward_snapshot"]["blocks"] == source_blocks
        assert posted["message"]["attachments"][0]["blocks"] == source_blocks
        assert not api("chat.update", {"channel": "C0000GEN", "ts": posted["ts"]})["ok"]
        assert not api(
            "chat.update",
            {
                "channel": "C0000GEN",
                "ts": posted["ts"],
                "text": "x",
                "attachments": [{"text": "forged"}],
            },
        )["ok"]
        archived = forward(
            source_channel="C0000OLD", source_ts="1761998400.000100", channel="C0000GEN"
        )
        assert archived["ok"]
        ts = posted["ts"]
        assert forward(source_channel="C0000GEN", source_ts=ts, channel="C0000ENG")[
            "ok"
        ]
        api(
            "chat.postMessage",
            {"channel": "C0000GEN", "text": "reply", "thread_ts": ts},
        )
        private_reply = client.get(
            "/ui/replies", params={"channel": "C0000GEN", "ts": ts}, headers=headers
        ).json()["messages"][0]
        public_reply = api("conversations.replies", {"channel": "C0000GEN", "ts": ts})[
            "messages"
        ][0]
        assert private_reply["forward_snapshot"]["text"] == "root"
        assert (
            "forward_snapshot" not in public_reply
            and public_reply["attachments"][0]["text"] == "root"
        )
        assert api("chat.delete", {"channel": "C0000GEN", "ts": ts})["ok"]
        rows = client.get(
            "/ui/history", params={"channel": "C0000GEN"}, headers=headers
        ).json()["messages"]
        tombstone = next(row for row in rows if row["ts"] == ts)
        assert set(tombstone) == {"ts", "thread_ts", "deleted", "reply_count"}


@pytest.mark.parametrize("deleted", [False, True])
def test_forward_waits_for_source_mutation(world_url: str, deleted: bool) -> None:
    headers = {"Authorization": "Bearer xoxp-ana"}
    app = create_ui_app(world_url)
    engine = create_engine(world_url)
    try:
        with TestClient(app) as client, Session(engine) as session:
            source = "C0000ENG"
            ts = "1793446800.000400"
            before = client.post(
                "/api/conversations.history",
                headers=headers,
                json={"channel": "C0000GEN"},
            ).json()["messages"]
            assert session.exec(
                select(Channel).where(Channel.id == source).with_for_update()
            ).one()
            original = session.get(Message, (source, 1793446800000400))
            assert original is not None
            original.text = "committed new body"
            original.deleted = deleted
            session.add(original)
            session.flush()
            attempted = Event()
            async_engine = app.state.sessions.kw["bind"].sync_engine

            def on_execute(
                conn: Any,
                cursor: Any,
                statement: str,
                parameters: Any,
                context: Any,
                executemany: bool,
            ) -> None:
                values = (
                    parameters.values() if isinstance(parameters, dict) else parameters
                )
                if "FOR UPDATE" in statement and source in values:
                    attempted.set()

            event.listen(async_engine, "before_cursor_execute", on_execute)
            try:
                with ThreadPoolExecutor(max_workers=1) as pool:
                    pending = pool.submit(
                        client.post,
                        "/ui/forward",
                        headers=headers,
                        json={
                            "source_channel": source,
                            "source_ts": ts,
                            "channel": "C0000GEN",
                        },
                    )
                    try:
                        assert attempted.wait(5), "forward did not attempt source lock"
                        session.commit()
                    finally:
                        session.rollback()
                    result = pending.result(timeout=10).json()
                if deleted:
                    assert result == {"ok": False, "error": "message_not_found"}
                    after = client.post(
                        "/api/conversations.history",
                        headers=headers,
                        json={"channel": "C0000GEN"},
                    ).json()["messages"]
                    assert after == before
                else:
                    assert result["ok"]
                    assert (
                        result["message"]["forward_snapshot"]["text"]
                        == "committed new body"
                    )
            finally:
                event.remove(async_engine, "before_cursor_execute", on_execute)
    finally:
        engine.dispose()


def test_concurrent_opposite_forwards_and_deleted_auth(world_url: str) -> None:
    headers = {"Authorization": "Bearer xoxp-ana"}
    with TestClient(create_ui_app(world_url)) as client:
        barrier = Barrier(2)

        def forward(source: str, dest: str, ts: str) -> dict[str, Any]:
            barrier.wait(timeout=5)
            return json_reply(
                client.post(
                    "/ui/forward",
                    headers=headers,
                    json={"source_channel": source, "source_ts": ts, "channel": dest},
                )
            )

        with ThreadPoolExecutor(max_workers=2) as pool:
            a = pool.submit(forward, "C0000ENG", "C0000GEN", "1793446800.000400")
            b = pool.submit(forward, "C0000GEN", "C0000ENG", "1793440800.000100")
            assert a.result(timeout=10)["ok"]
            assert b.result(timeout=10)["ok"]
        root = client.post(
            "/api/chat.postMessage",
            headers=headers,
            json={"channel": "C0000ENG", "text": "before"},
        ).json()["ts"]
        barrier = Barrier(2)

        def edit_original() -> dict[str, Any]:
            barrier.wait(timeout=5)
            return json_reply(
                client.post(
                    "/api/chat.update",
                    headers=headers,
                    json={"channel": "C0000ENG", "ts": root, "text": "after"},
                )
            )

        with ThreadPoolExecutor(max_workers=2) as pool:
            copied = pool.submit(forward, "C0000ENG", "C0000GEN", root)
            edited = pool.submit(edit_original)
            result = copied.result(timeout=10)
            assert edited.result(timeout=10)["ok"] and result["ok"]
            assert result["message"]["forward_snapshot"]["text"] in ("before", "after")

        root = client.post(
            "/api/chat.postMessage",
            headers=headers,
            json={"channel": "C0000ENG", "text": "delete race"},
        ).json()["ts"]
        barrier = Barrier(2)

        def delete_original() -> dict[str, Any]:
            barrier.wait(timeout=5)
            return json_reply(
                client.post(
                    "/api/chat.delete",
                    headers=headers,
                    json={"channel": "C0000ENG", "ts": root},
                )
            )

        with ThreadPoolExecutor(max_workers=2) as pool:
            copied = pool.submit(forward, "C0000ENG", "C0000GEN", root)
            deleted = pool.submit(delete_original)
            result = copied.result(timeout=10)
            assert deleted.result(timeout=10)["ok"]
            if result["ok"]:
                assert result["message"]["forward_snapshot"]["text"] == "delete race"
            else:
                assert result["error"] == "message_not_found"

        engine = create_engine(world_url)
        try:
            with Session(engine) as session:
                user = session.get(User, "U0000ANA")
                assert user is not None
                user.deleted = True
                session.add(user)
                session.commit()
            response = client.post(
                "/ui/forward",
                headers=headers,
                json={
                    "source_channel": "C0000ENG",
                    "source_ts": "1793446800.000400",
                    "channel": "C0000GEN",
                },
            )
            assert response.status_code == 401
        finally:
            engine.dispose()
