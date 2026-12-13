"""Each scenario grader on a real seeded world: right action passes, others fail."""

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from chatter.ui import create_ui_app as create_app
from chatter.world import drop_world, fresh_world
from chatter_rollout.scenario import BY_TASK, SCENARIOS, snapshot

ANA = {"Authorization": "Bearer xoxp-ana"}
Calls = list[tuple[str, dict[str, Any]]]

POST = ("chat.postMessage", {"channel": "C0000GEN", "text": "Owned synthetic rollout message."})
REPLY = ("chat.postMessage", {"channel": "C0000GEN", "text": "See you at 10:30.",
                              "thread_ts": "1793444400.000200"})
REACT = ("reactions.add", {"channel": "C0000ENG", "timestamp": "1793445000.000200",
                           "name": "eyes"})
CASES: dict[str, dict[str, Calls]] = {
    "post-v1": {"right": [POST], "wrong": [("chat.postMessage", {
        "channel": "C0000ENG", "text": "Owned synthetic rollout message."})],
        "plus_post_elsewhere": [POST, ("chat.postMessage", {
            "channel": "C0000LDS", "text": "x"})]},
    "thread-reply-v1": {
        "right": [REPLY],
        "wrong": [("chat.postMessage", {**REPLY[1], "thread_ts": "1793445000.000200",
                                        "channel": "C0000ENG"})],
        "top_level": [("chat.postMessage", {"channel": "C0000GEN",
                                            "text": "See you at 10:30."})],
        "broadcast": [("chat.postMessage", {**REPLY[1], "reply_broadcast": True})],
        "twice": [REPLY, REPLY],
    },
    "react-v1": {
        "right": [REACT],
        "wrong": [("reactions.add", {**REACT[1], "timestamp": "1793446800.000400"})],
        "wrong_emoji": [("reactions.add", {**REACT[1], "name": "thumbsup"})],
        "plus_post": [REACT, POST],
    },
}


@pytest.fixture
def world() -> Iterator[str]:
    url = fresh_world(prune_templates=False)
    try:
        yield url
    finally:
        drop_world(url)


def outcome(url: str, name: str, calls: Calls) -> bool | None:
    baseline = snapshot(url)
    with TestClient(create_app(url)) as client:
        for method, args in calls:
            if method == "ui:activity":  # what the web UI does on load
                assert client.get("/ui/activity?filter=all", headers=ANA).status_code == 200
                continue
            assert client.post(f"/api/{method}", json=args, headers=ANA).json()["ok"]
    return SCENARIOS[name].grade(baseline, snapshot(url))


@pytest.mark.parametrize(
    ("name", "case"), [(n, c) for n, cases in CASES.items() for c in cases]
)
def test_grader(world: str, name: str, case: str) -> None:
    assert outcome(world, name, CASES[name][case]) is (case == "right")


@pytest.mark.parametrize("name", SCENARIOS)
def test_own_read_state_is_ignored(world: str, name: str) -> None:
    """Viewing in the UI marks conversations read; that alone is not a change."""
    mark = [("conversations.mark", {"channel": c, "ts": "1793446800.000400"})
            for c in ("C0000ENG", "C0000GEN")]
    look = [("ui:activity", {})]
    assert outcome(world, name, CASES[name]["right"] + mark + look) is True


@pytest.mark.parametrize("name", SCENARIOS)
def test_other_users_read_state_is_a_change(world: str, name: str) -> None:
    baseline = snapshot(world)
    with TestClient(create_app(world)) as client:
        for method, args in CASES[name]["right"]:
            assert client.post(f"/api/{method}", json=args, headers=ANA).json()["ok"]
        assert client.post(
            "/api/conversations.mark", headers={"Authorization": "Bearer xoxp-ben"},
            json={"channel": "C0000ENG", "ts": "1793446800.000400"}).json()["ok"]
    assert SCENARIOS[name].grade(baseline, snapshot(world)) is False


@pytest.mark.parametrize("name", SCENARIOS)
def test_doing_nothing_fails(world: str, name: str) -> None:
    assert outcome(world, name, []) is False


def test_tasks_match_registry() -> None:
    from pathlib import Path

    root = Path(__file__).resolve().parents[3] / "tasks"
    for task, scenario in BY_TASK.items():
        assert (root / task / "instruction.md").read_text().strip() == scenario.instruction
