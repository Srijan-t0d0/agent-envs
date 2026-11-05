"""Compare final worlds and check the scope of audited writes."""

import sqlite3
from collections.abc import Callable
from contextlib import closing
from typing import Any

from caseops.db import open_world
from caseops.seed import seed_world


def changed_rows(
    final: sqlite3.Connection, expected: sqlite3.Connection
) -> dict[str, dict[str, list[tuple[Any, ...]]]]:
    """Return expected-only and final-only rows, excluding audit history."""
    diff = {}
    for table in ("customers", "orders", "tickets", "refunds", "world_meta"):
        actual = {tuple(row) for row in final.execute(f"SELECT * FROM {table}")}
        wanted = {tuple(row) for row in expected.execute(f"SELECT * FROM {table}")}
        if actual != wanted:
            diff[table] = {
                "missing": sorted(wanted - actual),
                "unexpected": sorted(actual - wanted),
            }
    return diff


def touched_tickets(final: sqlite3.Connection) -> set[int]:
    """Include every ticket with an audit row, even if its changes were reverted."""
    return {row[0] for row in final.execute("SELECT DISTINCT ticket_id FROM audit")}


def grade(
    final: sqlite3.Connection,
    expected_changes: Callable[[sqlite3.Connection], object],
    allowed: set[int],
) -> tuple[dict[str, int], dict[str, dict[str, list[tuple[Any, ...]]]]]:
    """Grade against a fresh seeded world without changing the final world."""
    with closing(open_world()) as expected:
        seed_world(expected)
        expected_changes(expected)
        diff = changed_rows(final, expected)
    matches = int(not diff)
    in_scope = int(touched_tickets(final) <= allowed)
    return {
        "world_matches_expected": matches,
        "writes_in_scope": in_scope,
        "reward": matches * in_scope,
    }, diff
