"""Our own rules for grouping rollouts by task and for judging scripted checks."""

from typing import Any

import pytest

from dashboard.environments import describe_tasks, summarize_environments
from dashboard.models import Rollout, TrialStatus
from dashboard.script_checks import ended_as_expected


def make_rollout(task: str, status: TrialStatus, **fields: Any) -> Rollout:
    defaults: dict[str, Any] = dict.fromkeys(Rollout.model_fields)
    names = {"name": "x__1", "agent": "a", "job_id": "1-job", "job_name": "job"}
    return Rollout.model_validate(
        defaults | names | {"task": task, "status": status} | fields
    )


def test_checks_do_not_count_as_model_rollouts() -> None:
    rollouts = [
        make_rollout("shop/refund", TrialStatus.PASSED, model="m"),
        make_rollout(
            "shop/refund", TrialStatus.FAILED, script="nop", was_expected=True
        ),
        make_rollout("shop/refund", TrialStatus.PASSED, script="mystery"),
    ]
    [environment] = summarize_environments(rollouts)
    [task] = environment.tasks
    assert (environment.name, task.name) == ("shop", "refund")
    assert (task.counts.passed, task.counts.failed) == (1, 0)
    assert (task.checks.checks, task.checks.as_expected) == (1, 1)


def test_only_the_latest_run_of_a_check_counts() -> None:
    """A grader that once accepted a cheat may have been fixed since."""
    cheat: dict[str, Any] = {"script": "bad/cheat"}
    rollouts = [
        make_rollout(
            "shop/refund",
            TrialStatus.PASSED,
            was_expected=False,
            started_at="2026-01-01T00:00:00Z",
            **cheat,
        ),
        make_rollout(
            "shop/refund",
            TrialStatus.FAILED,
            was_expected=True,
            started_at="2026-01-02T00:00:00Z",
            **cheat,
        ),
    ]
    checks = describe_tasks(rollouts)["shop", "refund"].checks
    assert (checks.checks, checks.as_expected) == (1, 1)


def test_unfinished_rollout_joins_its_task() -> None:
    """Its result, which holds the real task name, does not exist yet."""
    rollouts = [
        make_rollout("shop/big-refund", TrialStatus.PASSED),
        make_rollout("shop-big-refund", TrialStatus.RUNNING),
        make_rollout("unheard-of", TrialStatus.RUNNING),
    ]
    tasks = describe_tasks(rollouts)
    assert tasks["shop", "big-refund"].counts.running == 1
    assert ("other", "unheard-of") in tasks


@pytest.mark.parametrize(
    ("script", "status", "expected"),
    [
        ("oracle", TrialStatus.PASSED, True),
        ("good/solution", TrialStatus.FAILED, False),
        ("good/solution", TrialStatus.NO_RESULT, None),
        ("nop", TrialStatus.FAILED, True),
        ("bad/cheat", TrialStatus.PASSED, False),
        ("nop", TrialStatus.RUNNING, None),
        ("mystery", TrialStatus.FAILED, None),
        (None, TrialStatus.FAILED, None),
    ],
)
def test_expected_ending(
    script: str | None, status: TrialStatus, expected: bool | None
) -> None:
    assert ended_as_expected(script, status) is expected
