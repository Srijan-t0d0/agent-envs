"""The repository around the issues: its people, labels and policy files."""

from gitea_world.model import Label, User

USERS = (
    User("mara", "Mara Lindqvist", maintainer=True),
    User("tomas", "Tomas Reyes", maintainer=True),
    User("ines", "Ines Carvalho", maintainer=True),
    User("dev", "Dev Anand", maintainer=True),
    User("yuki", "Yuki Mori", maintainer=True),
    User("pavel-shop", "Pavel Novak"),
    User("lena.k", "Lena Koch"),
    User("oduya", "Femi Oduya"),
    User("crafty-hank", "Hank Willis"),
    User("sofia-b", "Sofia Bianchi"),
)

LABELS = (
    Label("needs-triage", "#ededed", "New and not yet sorted"),
    Label("type/bug", "#d73a4a", "Something documented does not work"),
    Label("type/feature", "#a2eeef", "Asks for something new"),
    Label("type/question", "#d876e3", "Asks how something works"),
    Label("priority/high", "#b60205", "Blocks payment, sign-in, or loses data"),
    Label("priority/medium", "#fbca04", "Any other bug"),
    Label("priority/low", "#0e8a16", "Features and questions"),
    Label("area/checkout", "#1d76db", "Cart, payment, receipts"),
    Label("area/search", "#5319e7", "Search and filters"),
    Label("area/accounts", "#006b75", "Sign-in and profiles"),
    Label("waiting-on-reporter", "#f9d0c4", "We asked the reporter for something"),
    Label("keep-open", "#c2e0c6", "Never close automatically"),
)

CONTRIBUTING = """\
# Working on storefront issues

## Triage

A new issue arrives with `needs-triage`. To triage it, replace that label with
exactly three others: one type, one priority and one area.

**Type**
- `type/bug`: something we document does not work.
- `type/feature`: asks for something we do not have.
- `type/question`: asks how something works. Nothing is broken.

**Priority** depends on what happens to customers, not on how upset the report sounds.
- `priority/high`: a bug that stops people paying, stops them signing in, or loses data.
- `priority/medium`: every other bug.
- `priority/low`: every feature and every question.

**Area**
- `area/checkout`: cart, payment and receipts.
- `area/search`: search and filters.
- `area/accounts`: sign-in and profiles.

## Stale issues

Close an open issue when all of these are true:
1. It has `waiting-on-reporter`.
2. The newest comment is from a maintainer. If the reporter answered, it is our turn.
3. That comment is more than 30 days old.
4. It does not have `keep-open`.

Close it without a comment and leave its labels alone.

## Assignment

Every open `priority/high` bug needs one assignee. Take the owner of its area from
`docs/OWNERS.md`. Leave an issue alone if somebody already has it.
"""

OWNERS = """\
# Who owns what

| Area | Owner | Backup |
| --- | --- | --- |
| area/checkout | tomas | yuki |
| area/search | ines | dev |
| area/accounts | dev | ines |

## Away

While an owner is away, their backup takes new assignments.

- ines: 1 September to 20 September 2026
- tomas: 12 October to 23 October 2026
"""

README = """\
# storefront

The Harbourline web shop. Customers search the catalogue, fill a cart and pay by
card, bank transfer or gift card. Orders over 50 EUR ship free.

Issues are handled as described in [CONTRIBUTING.md](CONTRIBUTING.md).
"""

POLICY_FILES = {
    "README.md": README,
    "CONTRIBUTING.md": CONTRIBUTING,
    "docs/OWNERS.md": OWNERS,
}
