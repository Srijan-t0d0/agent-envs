from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from chatter_rollout import app as rollout_app
from chatter_rollout.scenario import ACTOR, CHANNEL, TEXT, VERSION, _hash, grade


def snapshots() -> tuple[dict[str, Any], dict[str, Any]]:
    message = {
        "channel_id": CHANNEL,
        "ts": 1,
        "user_id": ACTOR,
        "text": TEXT,
        "thread_ts": None,
        "subtype": None,
        "deleted": False,
    }
    before: dict[str, Any] = {
        "version": VERSION,
        "tables": {"draft": [], "token": ["secret-hash"]},
        "messages": [],
        "target_draft": None,
    }
    after = deepcopy(before)
    after["messages"].append(message)
    return before, after


def test_exact_message_passes() -> None:
    before, after = snapshots()
    assert grade(before, after) is True


@pytest.mark.parametrize(
    "field,value",
    [
        ("user_id", "wrong"),
        ("text", "wrong"),
        ("thread_ts", 1),
        ("channel_id", "wrong"),
        ("deleted", True),
        ("subtype", "event"),
    ],
)
def test_wrong_message_fails(field: str, value: Any) -> None:
    before, after = snapshots()
    after["messages"][0][field] = value
    assert grade(before, after) is False


def test_unrelated_change_and_missing_final_fail() -> None:
    before, after = snapshots()
    after["tables"]["token"].append("changed")
    assert grade(before, after) is False
    assert grade(before, None) is None


def test_existing_messages_cannot_change_or_disappear() -> None:
    before, after = snapshots()
    before["messages"].append({"old": "message"})
    assert grade(before, after) is False
    after["messages"].append({"old": "changed"})
    assert grade(before, after) is False


def test_consumed_target_draft_only() -> None:
    before, after = snapshots()
    row = {
        "user_id": ACTOR,
        "channel_id": CHANNEL,
        "thread_ts": "",
        "text": "",
        "blocks": None,
        "revision": 2,
    }
    after["target_draft"] = {"hash": _hash(row), "revision": 2, "empty": True}
    after["tables"]["draft"] = [_hash(row)]
    assert grade(before, after) is True
    after["tables"]["draft"].append("unrelated")
    assert grade(before, after) is False
    after["target_draft"]["empty"] = False
    assert grade(before, after) is False


def test_local_proxy_boundaries(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    inner = FastAPI()

    @inner.get("/api/check")
    @inner.get("/ui/check")
    def check(request: Request) -> dict[str, str | None]:
        return {"authorization": request.headers.get("authorization")}

    monkeypatch.setattr(rollout_app, "create_ui_app", lambda _: inner)
    monkeypatch.setenv("CHATTER_TEST_TOKEN", "synthetic-secret")
    (tmp_path / "index.html").write_text("frontend")
    app = rollout_app.create_app("unused", tmp_path, 12345)
    with TestClient(app, base_url="http://127.0.0.1:12345") as client:
        for path in ("/api/check", "/ui/check"):
            assert client.get(path).json() == {
                "authorization": "Bearer synthetic-secret"
            }
            assert (
                client.get(
                    path, headers={"Authorization": "Bearer override"}
                ).status_code
                == 403
            )
        assert client.get("/").text == "frontend"
        assert client.get("/", headers={"Host": "evil.test"}).status_code == 403
        assert (
            client.get("/", headers={"Origin": "http://evil.test"}).status_code == 403
        )
        assert (
            client.get("/", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
        )
