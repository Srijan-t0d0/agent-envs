"""Shared grading compares final state and checks every audited ticket write."""

import sqlite3
from contextlib import closing

import pytest

from caseops.db import open_world
from caseops.domain import issue_refund, update_ticket
from caseops.grading import changed_rows, grade, touched_tickets
from caseops.seed import seed_world


def refund_oracle(connection: sqlite3.Connection) -> None:
    update_ticket(connection, 2, category="escalation", priority="urgent")


@pytest.mark.parametrize(
    ("apply_oracle", "collateral", "matches", "scope", "reward"),
    [(True, False, 1, 1, 1), (False, False, 0, 1, 0), (True, True, 1, 0, 0)],
)
def test_grade(
    apply_oracle: bool, collateral: bool, matches: int, scope: int, reward: int
) -> None:
    with closing(open_world()) as final:
        seed_world(final)
        if apply_oracle:
            refund_oracle(final)
        if collateral:
            update_ticket(final, 1, priority="high")
            update_ticket(final, 1, priority="normal")
        before = list(final.iterdump())
        scores, diff = grade(final, refund_oracle, {2})
        assert scores == {
            "world_matches_expected": matches,
            "writes_in_scope": scope,
            "reward": reward,
        }
        assert all(type(value) is int for value in scores.values())
        assert bool(diff) == (not matches)
        assert list(final.iterdump()) == before


@pytest.mark.parametrize("mistake", ["refund_the_limit", "category_only"])
def test_refund_task_specific_mistakes(mistake: str) -> None:
    with closing(open_world()) as final:
        seed_world(final)
        if mistake == "refund_the_limit":
            issue_refund(final, 2, 10000)
            refund_oracle(final)
        else:
            update_ticket(final, 2, category="escalation")
        scores, diff = grade(final, refund_oracle, {2})
        assert scores == {
            "world_matches_expected": 0,
            "writes_in_scope": 1,
            "reward": 0,
        }
        if mistake == "refund_the_limit":
            assert diff == {
                "refunds": {"missing": [], "unexpected": [(1, 102, 2, 10000)]}
            }
        else:
            assert set(diff) == {"tickets"}
            assert diff["tickets"]["missing"][0][6] == "urgent"
            assert diff["tickets"]["unexpected"][0][6] == "normal"


@pytest.mark.parametrize(
    ("table", "key", "mutation"),
    [
        (
            "customers",
            "id",
            "UPDATE customers SET name = name || ' changed' WHERE id IN (1, 2)",
        ),
        (
            "orders",
            "id",
            "UPDATE orders SET total_cents = total_cents + 1 WHERE id IN (101, 102)",
        ),
        ("tickets", "id", "UPDATE tickets SET priority = 'high' WHERE id IN (1, 2)"),
        ("refunds", "id", "UPDATE refunds SET amount_cents = amount_cents + 1"),
        ("world_meta", "key", "UPDATE world_meta SET value = value || ' changed'"),
    ],
)
def test_changed_rows_reports_sorted_tuples_in_both_directions(
    table: str, key: str, mutation: str
) -> None:
    with closing(open_world()) as final, closing(open_world()) as expected:
        for connection in (final, expected):
            seed_world(connection)
            connection.executescript(
                "INSERT INTO refunds VALUES (2, 102, 2, 200);"
                "INSERT INTO refunds VALUES (1, 101, 1, 100);"
            )
        assert changed_rows(final, expected) == {}
        final.executescript(mutation)
        query = f"SELECT * FROM {table} ORDER BY {key} DESC"
        old = [tuple(row) for row in expected.execute(query)]
        new = [tuple(row) for row in final.execute(query)]
        before = list(final.iterdump())
        assert changed_rows(final, expected) == {
            table: {
                "missing": sorted(row for row in old if row not in new),
                "unexpected": sorted(row for row in new if row not in old),
            }
        }
        assert list(final.iterdump()) == before


def test_audit_is_ignored_by_diff_but_all_actions_count_as_touches() -> None:
    with closing(open_world()) as final, closing(open_world()) as expected:
        seed_world(final)
        seed_world(expected)
        assert touched_tickets(final) == set()
        final.executemany(
            "INSERT INTO audit (ticket_id, action, before, after, at) "
            "VALUES (?, ?, '{}', '{}', '2026-09-15T12:00:00Z')",
            [(2, "update"), (1, "refund"), (3, "merge"), (2, "refund")],
        )
        before = list(final.iterdump())
        assert touched_tickets(final) == {1, 2, 3}
        assert changed_rows(final, expected) == {}
        assert list(final.iterdump()) == before
