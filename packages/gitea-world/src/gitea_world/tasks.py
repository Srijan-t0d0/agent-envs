"""The world the tasks run in, and the changes each task asks for."""

from dataclasses import dataclass

from gitea_world.background_issues import make_background_issues
from gitea_world.model import Issue, World
from gitea_world.repository import LABELS, POLICY_FILES, USERS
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


def _issues_in_number_order() -> tuple[Issue, ...]:
    """Every issue in number order: Gitea numbers them in the order they are made."""
    handwritten = [
        issue
        for issue, _ in (
            *ISSUES_TO_TRIAGE,
            *ISSUES_AWAITING_REPLY,
            *ASSIGNMENT_CANDIDATES,
        )
    ]
    return tuple(
        sorted(
            [*make_background_issues(BACKGROUND_ISSUE_COUNT), *handwritten],
            key=lambda issue: issue.at,
        )
    )


def build_world() -> World:
    return World(USERS, LABELS, POLICY_FILES, _issues_in_number_order())


def expected_changes() -> dict[str, dict[int, ExpectedChange]]:
    """For each task: issue number -> the state it must end in."""
    number_of = {
        issue.title: number
        for number, issue in enumerate(_issues_in_number_order(), start=1)
    }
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
    }
