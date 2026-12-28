"""A summary must not turn a broken world into a failure."""

from typing import Any

from rollout_engine.summary import summarize


def row(ident: str, status: str, **changes: Any) -> dict[str, Any]:
    return {
        "id": ident,
        "task": "/tasks/refund",
        "agent": {"kind": "nothing"},
        "status": status,
        "predecessor": None,
    } | changes


def test_broken_worlds_are_counted_apart_from_failures() -> None:
    refund, post = summarize(
        [
            row("a", "succeeded"),
            row("b", "task_failed"),
            row("c", "setup_error"),
            row("d", "verification_error", predecessor="c"),
            row("e", "agent_error"),
            row("f", "succeeded", task="/tasks/post"),
        ]
    )
    assert refund == {
        "task": "refund",
        "agent": {"kind": "nothing"},
        "attempts": 5,
        "by_status": {
            "succeeded": 1,
            "task_failed": 1,
            "setup_error": 1,
            "verification_error": 1,
            "agent_error": 1,
        },
        "passed": 1,
        "graded": 2,
        "broken_worlds": 2,
        "retried": 1,
    }
    assert (post["task"], post["attempts"], post["passed"]) == ("post", 1, 1)
