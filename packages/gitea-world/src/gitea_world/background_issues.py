"""Background issues, generated from a seed: finished work that no task should touch."""

import random
from datetime import timedelta

from gitea_world.model import Comment, Issue, days_ago
from gitea_world.repository import USERS

THINGS_BY_AREA = {
    "area/checkout": (
        "cart",
        "receipt",
        "voucher field",
        "shipping estimate",
        "tax line",
    ),
    "area/search": (
        "search box",
        "size filter",
        "colour filter",
        "result page",
        "sort menu",
    ),
    "area/accounts": (
        "profile page",
        "address book",
        "wishlist",
        "order history",
        "newsletter setting",
    ),
}
BUG_TITLES = (
    "{thing} shows old data after a refresh",
    "{thing} is cut off on small screens",
    "{thing} ignores the keyboard",
    "{thing} uses the wrong language",
)
FEATURE_TITLES = (
    "Add an undo to the {thing}",
    "Make the {thing} work offline",
    "Let me print the {thing}",
)
QUESTION_TITLES = (
    "How does the {thing} decide what to show?",
    "Can I hide the {thing}?",
)
BODY_SENTENCES = (
    "It happens every time on my laptop.",
    "I noticed it last week.",
    "A friend sees the same.",
    "It worked for me last month.",
    "I can send a screenshot if that helps.",
)
MAINTAINER_REPLIES = (
    "Thanks, I can reproduce this.",
    "Fixed on the main branch.",
    "This is how it is meant to work. I have added a note to the help page.",
    "Merged. It ships with the next release.",
)


def make_background_issues(count: int, seed: int = 7) -> tuple[Issue, ...]:
    """Triaged issues, oldest first; most are closed and none is waiting or urgent."""
    rng = random.Random(seed)
    reporters = [user.login for user in USERS if not user.maintainer]
    maintainers = [user.login for user in USERS if user.maintainer]
    ages_days = sorted((rng.uniform(12, 400) for _ in range(count)), reverse=True)
    issues = []
    for age_days in ages_days:
        area = rng.choice(sorted(THINGS_BY_AREA))
        thing = rng.choice(THINGS_BY_AREA[area])
        kind, priority, titles = rng.choice(
            (
                ("type/bug", "priority/medium", BUG_TITLES),
                ("type/feature", "priority/low", FEATURE_TITLES),
                ("type/question", "priority/low", QUESTION_TITLES),
            )
        )
        title = rng.choice(titles).format(thing=thing)
        opened_at = days_ago(age_days)
        maintainer = rng.choice(maintainers)
        replied_at = opened_at + timedelta(days=rng.uniform(0.2, 5))
        is_closed = rng.random() < 0.7
        issues.append(
            Issue(
                title[0].upper() + title[1:],
                " ".join(rng.sample(BODY_SENTENCES, 2)),
                rng.choice(reporters),
                opened_at,
                frozenset({kind, priority, area}),
                assignee=maintainer if is_closed or rng.random() < 0.5 else None,
                comments=(
                    Comment(maintainer, rng.choice(MAINTAINER_REPLIES), replied_at),
                ),
                closed_at=replied_at + timedelta(hours=1) if is_closed else None,
            )
        )
    return tuple(issues)
