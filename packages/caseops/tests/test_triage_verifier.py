"""The task verifier accepts split updates but rejects collateral changes."""

import runpy
from contextlib import closing
from pathlib import Path

import pytest

from caseops.db import open_world
from caseops.domain import update_ticket
from caseops.seed import seed_world

VERIFY = (
    Path(__file__).resolve().parents[3] / "tasks/triage-damaged-box/tests/verify.py"
)
grade = runpy.run_path(str(VERIFY))["grade"]


@pytest.mark.parametrize(
    ("mutation", "expected"),
    [
        (None, (1, 1, 1, 1)),
        ("DELETE FROM audit", (1, 1, 1, 1)),
        ("UPDATE tickets SET priority = 'normal' WHERE id = 7", (0, 0, 0, 1)),
        ("DELETE FROM audit; DELETE FROM tickets WHERE id = 7", (0, 0, 0, 1)),
        ("UPDATE customers SET name = 'Changed' WHERE id = 1", (0, 1, 0, 1)),
        (
            "UPDATE orders SET total_cents = total_cents + 1 WHERE id = 101",
            (0, 1, 0, 1),
        ),
        ("UPDATE tickets SET priority = 'high' WHERE id = 1", (0, 1, 0, 1)),
        ("INSERT INTO refunds VALUES (999, 101, 1, 1)", (0, 1, 0, 1)),
        ("DELETE FROM world_meta", (0, 1, 0, 1)),
        ("UPDATE audit SET ticket_id = 1", (0, 1, 1, 0)),
        ("UPDATE audit SET action = 'refund'", (0, 1, 1, 0)),
    ],
)
def test_grade(mutation: str | None, expected: tuple[int, ...]) -> None:
    with closing(open_world()) as final:
        seed_world(final)
        update_ticket(final, 7, category="shipping")
        update_ticket(final, 7, priority="high")
        if mutation is not None:
            final.executescript(mutation)
        result = grade(final)
        assert list(result) == [
            "reward",
            "ticket_7_triaged",
            "world_matches_expected",
            "writes_only_ticket_7",
        ]
        assert tuple(result.values()) == expected
        assert all(type(value) is int for value in result.values())
