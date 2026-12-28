"""The seeded world agrees with its own written policy."""

from collections import Counter
from dataclasses import replace
from datetime import date, timedelta

import pytest

from gitea_world.model import NOW, Issue, World
from gitea_world.repository import USERS
from gitea_world.task_issues import ISSUES_TO_TRIAGE
from gitea_world.tasks import WORLDS, expected_changes

ISSUES = dict(enumerate(WORLDS["storefront"].issues, start=1))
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


@pytest.mark.parametrize("world", WORLDS.values(), ids=WORLDS)
def test_issue_numbers_follow_dates(world: World) -> None:
    dates = [issue.at for issue in world.issues]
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


# The weekly review: after the expected changes, its policy must have nothing left to do.

LEAVE = (
    ("ines", date(2026, 9, 1), date(2026, 9, 20)),
    ("dev", date(2026, 10, 5), date(2026, 10, 15)),
    ("tomas", date(2026, 10, 12), date(2026, 10, 23)),
    ("yuki", date(2026, 10, 19), date(2026, 10, 30)),
)
AWAY = {login for login, first, last in LEAVE if first <= NOW.date() <= last}
OWNER_AND_BACKUP = {
    "area/checkout": ("tomas", "yuki"),
    "area/search": ("ines", "dev"),
    "area/accounts": ("dev", "tomas"),
}


def reviewed_issues() -> dict[int, tuple[Issue, Issue]]:
    """Issue number -> the open issue before and after the expected changes."""
    changes = expected_changes()["weekly-review"]
    issues = {}
    for number, before in enumerate(WORLDS["weekly-review"].issues, start=1):
        if before.closed_at:
            assert number not in changes
            continue
        after = before
        if change := changes.get(number):
            after = replace(
                before,
                labels=before.labels if change.labels is None else change.labels,
                assignee=change.assignee or before.assignee,
                closed_at=NOW if change.closed else None,
            )
        issues[number] = (before, after)
    return issues


def newest_counting_author_and_age(issue: Issue) -> tuple[str, timedelta]:
    newest = [c for c in issue.comments if c.author in MAINTAINERS | {issue.author}][-1]
    return newest.author, NOW - newest.at


def test_review_sorts_every_new_issue() -> None:
    for before, after in reviewed_issues().values():
        if "needs-triage" in before.labels and "duplicate" not in after.labels:
            kinds = sorted(name.split("/")[0] for name in after.labels)
            assert kinds == ["area", "priority", "type"]
            assert after.closed_at is None


def test_review_duplicates_name_an_older_issue_that_stays_open() -> None:
    issues = reviewed_issues()
    duplicates = {
        number: change
        for number, change in expected_changes()["weekly-review"].items()
        if change.new_comment
    }
    assert duplicates
    for number, change in duplicates.items():
        assert change.closed
        assert change.labels == frozenset({"duplicate"})
        older = int((change.new_comment or "").removeprefix("Duplicate of #"))
        assert older < number
        assert issues[older][1].closed_at is None


def test_review_follows_up_on_every_waiting_issue() -> None:
    for before, after in reviewed_issues().values():
        if "waiting-on-reporter" not in before.labels:
            continue
        author, age = newest_counting_author_and_age(before)
        answered = author == before.author
        protected = bool({"keep-open", "priority/high"} & before.labels)
        stale = not answered and age > timedelta(days=30) and not protected
        assert ("waiting-on-reporter" not in after.labels) == answered
        assert (after.closed_at is not None) == stale


def test_review_shares_out_urgent_bugs_by_the_limit() -> None:
    kept: dict[int, str] = {}
    to_give_out: dict[int, Issue] = {}
    for number, (before, after) in reviewed_issues().items():
        is_urgent = {"type/bug", "priority/high"} <= after.labels
        if after.closed_at or not is_urgent:
            assert after.assignee == before.assignee
        elif before.assignee and before.assignee not in AWAY:
            kept[number] = before.assignee
        else:
            to_give_out[number] = after

    assigned = dict(kept)
    for number, issue in sorted(to_give_out.items()):
        load = Counter(assigned.values())
        (area,) = OWNER_AND_BACKUP.keys() & issue.labels
        free = [p for p in OWNER_AND_BACKUP[area] if p not in AWAY and load[p] < 3]
        assigned[number] = free[0] if free else "mara"

    reviewed = reviewed_issues()
    assert assigned == {number: reviewed[number][1].assignee for number in assigned}
