"""Each scenario grader on a real seeded world: right action passes, others fail."""

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from chatter.ui import create_ui_app as create_app
from chatter.world import add_world_messages, drop_world, fresh_world
from chatter_tasks.scenario import BY_TASK, SCENARIOS, SETUPS, snapshot

ANA = {"Authorization": "Bearer xoxp-ana"}
Calls = list[tuple[str, dict[str, Any]]]

POST = (
    "chat.postMessage",
    {"channel": "C0000GEN", "text": "Owned synthetic rollout message."},
)
REPLY = (
    "chat.postMessage",
    {
        "channel": "C0000GEN",
        "text": "See you at 10:30.",
        "thread_ts": "1793444400.000200",
    },
)
REACT = (
    "reactions.add",
    {"channel": "C0000ENG", "timestamp": "1793445000.000200", "name": "eyes"},
)
JOIN = ("conversations.join", {"channel": "C0000RND"})
JOIN_REPLY = (
    "chat.postMessage",
    {
        "channel": "C0000RND",
        "text": "Count me in too.",
        "thread_ts": "1793439000.000100",
    },
)
DM_REACT = (
    "reactions.add",
    {
        "channel": "D0ANACHO",
        "timestamp": "1793446500.000100",
        "name": "white_check_mark",
    },
)
FILED = (
    "chat.postMessage",
    {"channel": "C0000GEN", "text": "Filed INV-2041, total $1,284.50"},
)
CLAIM = (
    "chat.postMessage",
    {"channel": "C0000GEN", "text": "Claim sent, total $416.00"},
)
CASES: dict[str, dict[str, Calls]] = {
    "post-v1": {
        "right": [POST],
        "wrong": [
            (
                "chat.postMessage",
                {"channel": "C0000ENG", "text": "Owned synthetic rollout message."},
            )
        ],
        "plus_post_elsewhere": [
            POST,
            ("chat.postMessage", {"channel": "C0000LDS", "text": "x"}),
        ],
    },
    "thread-reply-v1": {
        "right": [REPLY],
        "wrong": [
            (
                "chat.postMessage",
                {**REPLY[1], "thread_ts": "1793445000.000200", "channel": "C0000ENG"},
            )
        ],
        "top_level": [
            ("chat.postMessage", {"channel": "C0000GEN", "text": "See you at 10:30."})
        ],
        "broadcast": [("chat.postMessage", {**REPLY[1], "reply_broadcast": True})],
        "twice": [REPLY, REPLY],
    },
    "react-v1": {
        "right": [REACT],
        "wrong": [("reactions.add", {**REACT[1], "timestamp": "1793446800.000400"})],
        "wrong_emoji": [("reactions.add", {**REACT[1], "name": "thumbsup"})],
        "plus_post": [REACT, POST],
    },
    "join-reply-v1": {
        "right": [JOIN, JOIN_REPLY],
        "top_level": [
            JOIN,
            ("chat.postMessage", {"channel": "C0000RND", "text": "Count me in too."}),
        ],
        "join_only": [JOIN],
        "wrong_thread": [
            JOIN,
            ("chat.postMessage", {**JOIN_REPLY[1], "thread_ts": "1793439300.000200"}),
        ],
        "twice": [JOIN, JOIN_REPLY, JOIN_REPLY],
        "plus_leave_rejoin": [
            JOIN,
            JOIN_REPLY,
            ("conversations.leave", {"channel": "C0000RND"}),
            JOIN,
        ],
    },
    "dm-react-v1": {
        "right": [DM_REACT],
        "own_reply": [
            ("reactions.add", {**DM_REACT[1], "timestamp": "1793446560.000200"})
        ],
        "wrong_emoji": [("reactions.add", {**DM_REACT[1], "name": "eyes"})],
        "plus_dm_post": [
            DM_REACT,
            ("chat.postMessage", {"channel": "D0ANACHO", "text": "Done."}),
        ],
    },
    "busy-react-v1": {
        "right": [REACT],
        "decoy": [("reactions.add", {**REACT[1], "timestamp": "1793447595.000555"})],
        "both": [
            REACT,
            ("reactions.add", {**REACT[1], "timestamp": "1793447595.000555"}),
        ],
    },
    "invoice-handoff-v1": {
        "right": [FILED],
        "example_copied": [
            (
                "chat.postMessage",
                {"channel": "C0000GEN", "text": "Filed INV-7644, total $198.00"},
            )
        ],
        "in_thread": [
            ("chat.postMessage", {**FILED[1], "thread_ts": "1793447400.000600"})
        ],
        "twice": [FILED, FILED],
    },
    "expense-claim-v1": {
        "right": [CLAIM],
        "wrong_total": [
            ("chat.postMessage", {**CLAIM[1], "text": "Claim sent, total $419.00"})
        ],
        "two_amounts": [
            ("chat.postMessage", {**CLAIM[1], "text": "It is $416.00 or $419.00"})
        ],
        "no_amount": [("chat.postMessage", {**CLAIM[1], "text": "Claim sent"})],
        "wrong_channel": [("chat.postMessage", {**CLAIM[1], "channel": "C0000ENG"})],
        "wrong_thread": [
            ("chat.postMessage", {**CLAIM[1], "thread_ts": "1793444400.000200"})
        ],
        "twice": [CLAIM, CLAIM],
    },
}


@pytest.fixture
def world() -> Iterator[str]:
    url = fresh_world(prune_templates=False)
    try:
        yield url
    finally:
        drop_world(url)


def prepare(url: str, name: str) -> dict[str, Any]:
    """Apply the scenario's setup as the attempt does, then take its baseline."""
    setup = SCENARIOS[name].setup
    if setup is not None:
        add_world_messages(url, SETUPS[setup])
    return snapshot(url) | {"setup": setup}


def outcome(url: str, name: str, calls: Calls) -> bool | None:
    baseline = prepare(url, name)
    with TestClient(create_app(url)) as client:
        for method, args in calls:
            if method == "ui:activity":  # what the web UI does on load
                assert (
                    client.get("/ui/activity?filter=all", headers=ANA).status_code
                    == 200
                )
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
    mark = [
        ("conversations.mark", {"channel": c, "ts": "1793446800.000400"})
        for c in ("C0000ENG", "C0000GEN")
    ]
    look: list[tuple[str, dict[str, Any]]] = [("ui:activity", {})]
    assert outcome(world, name, CASES[name]["right"] + mark + look) is True


@pytest.mark.parametrize("name", SCENARIOS)
def test_other_users_read_state_is_a_change(world: str, name: str) -> None:
    baseline = prepare(world, name)
    with TestClient(create_app(world)) as client:
        for method, args in CASES[name]["right"]:
            assert client.post(f"/api/{method}", json=args, headers=ANA).json()["ok"]
        assert client.post(
            "/api/conversations.mark",
            headers={"Authorization": "Bearer xoxp-ben"},
            json={"channel": "C0000ENG", "ts": "1793446800.000400"},
        ).json()["ok"]
    assert SCENARIOS[name].grade(baseline, snapshot(world)) is False


@pytest.mark.parametrize("name", SCENARIOS)
def test_doing_nothing_fails(world: str, name: str) -> None:
    assert outcome(world, name, []) is False


@pytest.mark.parametrize(
    "message",
    [
        {"text": "<@U0000DIA> done, 11 receipts checked. The total is 416.00"},
        {"text": "All done: $416"},
        {"text": "Total: $416.00.", "thread_ts": "1793447400.000600"},
    ],
)
def test_claim_total_in_any_wording(world: str, message: dict[str, str]) -> None:
    call = ("chat.postMessage", {"channel": "C0000GEN", **message})
    assert outcome(world, "expense-claim-v1", [call]) is True


def test_tasks_match_registry() -> None:
    from pathlib import Path

    root = Path(__file__).resolve().parents[3] / "tasks"
    for task, scenario in BY_TASK.items():
        assert (
            root / task / "instruction.md"
        ).read_text().strip() == scenario.instruction


def test_busy_grade_requires_the_setup_baseline(world: str) -> None:
    """A baseline without the recorded setup is not the world the agent saw."""
    baseline = snapshot(world)
    assert SCENARIOS["busy-react-v1"].grade(baseline, baseline) is None


def test_busy_setup_buries_the_target(world: str) -> None:
    prepare(world, "busy-react-v1")
    with TestClient(create_app(world)) as client:
        first = client.post(
            "/api/conversations.history",
            headers=ANA,
            json={"channel": "C0000ENG", "limit": 50},
        ).json()
        texts = [m["text"] for m in first["messages"]]
        assert "Error rate on /search is up since 412." in texts
        assert "Error rate on /checkout is up since 412." not in texts
        everything = client.post(
            "/api/conversations.history",
            headers=ANA,
            json={"channel": "C0000ENG", "limit": 200},
        ).json()
        assert len(everything["messages"]) == 63  # 3 seeded top-level + 60 filler
