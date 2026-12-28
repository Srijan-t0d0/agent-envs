"""What a seeded Gitea world contains, as plain data."""

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

# The world's fixed "today". Every seeded date is counted back from it.
NOW = datetime(2026, 10, 15, 9, 0, tzinfo=UTC)
ORG = "harbourline"
REPO = "storefront"
# Gitea keeps an issue's comments and events in one table, told apart by a type.
WRITTEN_COMMENT = 0
MENTIONED_ELSEWHERE = (3, 5)  # added to an issue when text on another one names it
AGENT_LOGIN = "mara"  # the maintainer whose token the agent's tools use


def days_ago(days: float) -> datetime:
    return NOW - timedelta(days=days)


@dataclass(frozen=True)
class User:
    login: str
    full_name: str
    maintainer: bool = False


@dataclass(frozen=True)
class Label:
    name: str
    color: str
    description: str


@dataclass(frozen=True)
class Comment:
    author: str
    body: str
    at: datetime


@dataclass(frozen=True)
class Issue:
    title: str
    body: str
    author: str
    at: datetime
    labels: frozenset[str] = frozenset()
    assignee: str | None = None
    comments: tuple[Comment, ...] = ()
    closed_at: datetime | None = None

    @property
    def last_activity(self) -> datetime:
        return max(
            [self.at, *(c.at for c in self.comments)]
            + ([self.closed_at] if self.closed_at else [])
        )


@dataclass(frozen=True)
class World:
    users: tuple[User, ...]
    labels: tuple[Label, ...]
    files: dict[str, str]
    issues: tuple[Issue, ...] = field(default=())  # issue number = position + 1
