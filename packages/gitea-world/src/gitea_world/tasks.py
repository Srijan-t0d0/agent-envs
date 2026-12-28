"""The worlds the tasks run in, and the changes each task asks for."""

from collections.abc import Iterable
from dataclasses import dataclass

from gitea_world.background_issues import make_background_issues
from gitea_world.model import Issue, World
from gitea_world.repository import LABELS, POLICY_FILES, USERS
from gitea_world.review_issues import REVIEWED_ISSUES, ReviewOutcome
from gitea_world.review_policy import REVIEW_FILES, REVIEW_LABELS
from gitea_world.task_issues import (
    ASSIGNMENT_CANDIDATES,
    ISSUES_AWAITING_REPLY,
    ISSUES_TO_TRIAGE,
)

BACKGROUND_ISSUE_COUNT = 45


@dataclass(frozen=True)
class ExpectedChange:
    """The wanted end state of one issue. None means that part must not change."""

    labels: frozenset[str] | None = None
    assignee: str | None = None
    closed: bool = False
    new_comment: str | None = None


def _in_number_order(handwritten: Iterable[Issue]) -> tuple[Issue, ...]:
    """Every issue in number order: Gitea numbers them in the order they are made."""
    return tuple(
        sorted(
            [*make_background_issues(BACKGROUND_ISSUE_COUNT), *handwritten],
            key=lambda issue: issue.at,
        )
    )


def _build_storefront() -> World:
    """The world of the three single-job tasks."""
    handwritten = (
        issue
        for issue, _ in (
            *ISSUES_TO_TRIAGE,
            *ISSUES_AWAITING_REPLY,
            *ASSIGNMENT_CANDIDATES,
        )
    )
    return World(USERS, LABELS, POLICY_FILES, _in_number_order(handwritten))


def _build_weekly_review() -> World:
    """The same shop with a longer policy, where one job's result decides the next."""
    handwritten = (issue for issue, _ in REVIEWED_ISSUES)
    return World(USERS, REVIEW_LABELS, REVIEW_FILES, _in_number_order(handwritten))


WORLDS = {
    "storefront": _build_storefront(),
    "weekly-review": _build_weekly_review(),
}


def expected_changes() -> dict[str, dict[int, ExpectedChange]]:
    """For each task: issue number -> the state it must end in."""
    number_of = _numbers_by_title(WORLDS["storefront"])
    return {
        "triage-new-issues": {
            number_of[issue.title]: ExpectedChange(labels=labels)
            for issue, labels in ISSUES_TO_TRIAGE
        },
        "close-stale-issues": {
            number_of[issue.title]: ExpectedChange(closed=True)
            for issue, should_close in ISSUES_AWAITING_REPLY
            if should_close
        },
        "assign-owners": {
            number_of[issue.title]: ExpectedChange(assignee=owner)
            for issue, owner in ASSIGNMENT_CANDIDATES
            if owner is not None
        },
        "weekly-review": _review_changes(),
    }


def _review_changes() -> dict[int, ExpectedChange]:
    number_of = _numbers_by_title(WORLDS["weekly-review"])

    def to_change(outcome: ReviewOutcome) -> ExpectedChange:
        older = outcome.duplicate_of
        return ExpectedChange(
            labels=outcome.labels,
            assignee=outcome.assignee,
            closed=outcome.closed,
            new_comment=f"Duplicate of #{number_of[older]}" if older else None,
        )

    return {
        number_of[issue.title]: to_change(outcome)
        for issue, outcome in REVIEWED_ISSUES
        if outcome is not None
    }


def _numbers_by_title(world: World) -> dict[str, int]:
    return {issue.title: number for number, issue in enumerate(world.issues, start=1)}
