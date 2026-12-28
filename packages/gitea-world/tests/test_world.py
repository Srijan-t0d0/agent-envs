"""The seeded world agrees with its own written policy."""

from datetime import timedelta

import pytest

from gitea_world.model import NOW, Issue
from gitea_world.repository import USERS
from gitea_world.task_issues import ISSUES_TO_TRIAGE
from gitea_world.tasks import build_world, expected_changes

ISSUES = dict(enumerate(build_world().issues, start=1))
MAINTAINERS = {user.login for user in USERS if user.maintainer}


def is_stale(issue: Issue) -> bool:
    """The four rules from CONTRIBUTING.md, read independently of the answers."""
    return (
        issue.closed_at is None
        and "waiting-on-reporter" in issue.labels
        and "keep-open" not in issue.labels
        and bool(issue.comments)
        and issue.comments[-1].author in MAINTAINERS
        and NOW - issue.comments[-1].at > timedelta(days=30)
    )


def test_world_is_the_same_every_time() -> None:
    assert build_world() == build_world()


def test_issue_numbers_follow_dates() -> None:
    dates = [issue.at for issue in ISSUES.values()]
    assert dates == sorted(dates)
    assert dates[-1] < NOW


def test_stale_answers_match_the_policy_over_the_whole_world() -> None:
    stale = {number for number, issue in ISSUES.items() if is_stale(issue)}
    assert stale == expected_changes()["close-stale-issues"].keys()


def test_assignment_answers_cover_every_unowned_urgent_bug() -> None:
    unowned = {
        number
        for number, issue in ISSUES.items()
        if issue.closed_at is None
        and {"type/bug", "priority/high"} <= issue.labels
        and issue.assignee is None
    }
    assert unowned == expected_changes()["assign-owners"].keys()


def test_triage_answers_cover_every_new_issue() -> None:
    new = {number for number, issue in ISSUES.items() if "needs-triage" in issue.labels}
    assert new == expected_changes()["triage-new-issues"].keys()


@pytest.mark.parametrize("labels", [labels for _, labels in ISSUES_TO_TRIAGE])
def test_each_triage_answer_has_one_label_of_each_kind(labels: frozenset[str]) -> None:
    assert sorted(name.split("/")[0] for name in labels) == ["area", "priority", "type"]
