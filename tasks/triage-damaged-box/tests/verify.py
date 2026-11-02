"""Grade triage correctness, final-world integrity, and audit scope."""

import json
import sqlite3
import sys
from contextlib import closing

from caseops.db import connect, open_world
from caseops.domain import update_ticket
from caseops.seed import seed_world


def grade(final: sqlite3.Connection) -> dict[str, int]:
    ticket = final.execute(
        "SELECT category, priority FROM tickets WHERE id = 7"
    ).fetchone()
    ticket_7_triaged = int(ticket is not None and tuple(ticket) == ("shipping", "high"))

    with closing(open_world()) as expected:
        seed_world(expected)
        update_ticket(expected, 7, category="shipping", priority="high")
        world_matches_expected = int(
            all(
                [tuple(row) for row in final.execute(query)]
                == [tuple(row) for row in expected.execute(query)]
                for query in (
                    "SELECT * FROM customers ORDER BY id",
                    "SELECT * FROM orders ORDER BY id",
                    "SELECT * FROM tickets ORDER BY id",
                    "SELECT * FROM refunds ORDER BY id",
                    "SELECT * FROM world_meta ORDER BY key",
                )
            )
        )

    writes_only_ticket_7 = int(
        all(
            ticket_id == 7 and action == "update"
            for ticket_id, action in final.execute(
                "SELECT ticket_id, action FROM audit"
            )
        )
    )
    return {
        "reward": int(
            ticket_7_triaged and world_matches_expected and writes_only_ticket_7
        ),
        "ticket_7_triaged": ticket_7_triaged,
        "world_matches_expected": world_matches_expected,
        "writes_only_ticket_7": writes_only_ticket_7,
    }


if __name__ == "__main__":
    with closing(connect(sys.argv[1])) as final:
        print(json.dumps(grade(final)))
