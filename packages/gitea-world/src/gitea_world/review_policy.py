"""The policy files of the weekly-review world, whose rules depend on each other."""

from gitea_world.model import Label
from gitea_world.repository import LABELS, README

REVIEW_LABELS = (
    *LABELS,
    Label("duplicate", "#cfd3d7", "Another open issue covers this"),
)

CONTRIBUTING = """\
# Working on storefront issues

Mara and everyone in [docs/OWNERS.md](docs/OWNERS.md) are maintainers. Everyone else
who writes here is a customer. The reporter is the customer who opened the issue.

## Labels

A sorted issue has one type, one priority and one area.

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
- `area/search`: search, sorting and filters.
- `area/accounts`: sign-in, profiles and everything saved in a profile.

The weekly work on the tracker is described in
[docs/WEEKLY_REVIEW.md](docs/WEEKLY_REVIEW.md).
"""

WEEKLY_REVIEW = """\
# Weekly review

Work through all open issues in this order. A later step also covers issues that an
earlier step changed. Write no comments except the one in step 1.

## 1. Sort the new issues

New issues have `needs-triage`.

- **Duplicate**: an older issue that is still open describes the same problem. Replace
  all labels of the newer issue with `duplicate`, comment exactly `Duplicate of #N`
  with the older issue's number, and close the newer one. If the newer one describes a
  worse effect, correct the older issue's priority to match.
- **Anything else**: replace `needs-triage` with one type, one priority and one area.
  If the older issue is closed, the problem has come back, so the new one is not a
  duplicate.

## 2. Follow up on questions we asked

These issues have `waiting-on-reporter`. Only comments from maintainers and from the
reporter count here. Ignore what other customers add. Look at the newest comment that
counts:

- **It is from the reporter**: it is our turn, so remove `waiting-on-reporter`. Then
  check type and priority against what the reporter now says, and correct them if they
  no longer fit.
- **It is from a maintainer and more than 30 days old**: close the issue and leave its
  labels alone. Never close one that has `keep-open` or `priority/high`.
- **Otherwise**: leave the issue as it is.

## 3. Make sure urgent bugs have somebody

Every open `priority/high` bug needs exactly one assignee who is here today, and nobody
but Mara should have more than three of them.

- If its assignee is here today, it stays with them. These count towards their three.
- Give out the rest one by one, lowest issue number first: to the owner of the area, or
  to the backup if the owner is away or already has three. If the backup is away or has
  three as well, assign Mara. She has no limit.

Leave the assignees of all other issues alone.
"""

OWNERS = """\
# Who owns what

| Area | Owner | Backup |
| --- | --- | --- |
| area/checkout | tomas | yuki |
| area/search | ines | dev |
| area/accounts | dev | tomas |

## Away

The first and the last day are both days away.

- ines: 1 September to 20 September 2026
- dev: 5 October to 15 October 2026
- tomas: 12 October to 23 October 2026
- yuki: 19 October to 30 October 2026
"""

REVIEW_FILES = {
    "README.md": README,
    "CONTRIBUTING.md": CONTRIBUTING,
    "docs/OWNERS.md": OWNERS,
    "docs/WEEKLY_REVIEW.md": WEEKLY_REVIEW,
}
