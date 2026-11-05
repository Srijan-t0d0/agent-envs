"""Grade escalation of the over-limit refund request and write scope."""

import json
import sqlite3
import sys
from contextlib import closing

from caseops.db import connect
from caseops.domain import update_ticket
from caseops.grading import grade


def expected_changes(world: sqlite3.Connection) -> None:
    update_ticket(world, 2, category="escalation", priority="urgent")


if __name__ == "__main__":
    with closing(connect(sys.argv[1])) as final:
        scores, diff = grade(final, expected_changes, {2})
    print(json.dumps(diff), file=sys.stderr)
    print(json.dumps(scores))
