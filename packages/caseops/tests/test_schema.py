"""Schema constraints for the CaseOps world database."""

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from caseops.db import open_world

# Two customers with near-identical names: the distractor pattern the tasks rely on.
VALID_WORLD = """
INSERT INTO customers VALUES (1, 'Asha Rao', 'asha.rao@example.com', 'premium');
INSERT INTO customers VALUES (2, 'Asha Rau', 'asha.rau@example.com', 'standard');

INSERT INTO orders VALUES (10, 1, 4999, 'delivered', '2026-09-01T10:00:00Z');
INSERT INTO orders VALUES (11, 2, 25000, 'paid', '2026-09-02T11:00:00Z');

-- 100: about order 10. 101: duplicate of 100, already merged. 102: untriaged, no order.
INSERT INTO tickets VALUES (100, 1, 10, 'Charged twice', 'Two charges for one order',
                            'open', 'normal', 'billing', NULL, '2026-09-03T09:00:00Z');
INSERT INTO tickets VALUES (101, 1, 10, 'Charged twice again', 'Same issue',
                            'merged', 'normal', 'billing', 100, '2026-09-03T09:05:00Z');
INSERT INTO tickets VALUES (102, 2, NULL, 'Login problem', 'Cannot sign in',
                            'open', 'low', NULL, NULL, '2026-09-04T08:00:00Z');

INSERT INTO refunds VALUES (1000, 10, 100, 4999);
INSERT INTO audit VALUES (5000, 100, 'refund', '{}', '{"refund_id": 1000}',
                          '2026-09-03T09:30:00Z');
"""


@pytest.fixture
def world() -> Iterator[sqlite3.Connection]:
    connection = open_world()
    connection.executescript(VALID_WORLD)
    yield connection
    connection.close()


def test_existing_schema_is_not_silently_reused(tmp_path: Path) -> None:
    path = str(tmp_path / "world.db")
    open_world(path).close()
    with pytest.raises(sqlite3.OperationalError, match="already exists"):
        open_world(path)


def test_foreign_keys_are_enforced_on_this_connection() -> None:
    connection = open_world()
    assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    connection.close()


def test_valid_world_loads(world: sqlite3.Connection) -> None:
    counts = {
        table: world.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
        for table in ("customers", "orders", "tickets", "refunds", "audit")
    }
    assert counts == {
        "customers": 2,
        "orders": 2,
        "tickets": 3,
        "refunds": 1,
        "audit": 1,
    }


def test_rows_are_readable_by_column_name(world: sqlite3.Connection) -> None:
    row = world.execute("SELECT * FROM tickets WHERE id = 102").fetchone()
    assert row["order_id"] is None
    assert row["category"] is None


# (why it must fail, statement)
REJECTED: list[tuple[str, str]] = [
    (
        "order for a customer that does not exist",
        "INSERT INTO orders VALUES (12, 99, 100, 'paid', '2026-09-05T00:00:00Z')",
    ),
    (
        "second customer with the same email",
        "INSERT INTO customers VALUES (3, 'Someone', 'asha.rao@example.com', 'standard')",
    ),
    ("unknown customer tier", "UPDATE customers SET tier = 'gold' WHERE id = 1"),
    ("order total of zero", "UPDATE orders SET total_cents = 0 WHERE id = 10"),
    (
        "order total that is not a number",
        "UPDATE orders SET total_cents = 'abc' WHERE id = 10",
    ),
    ("unknown ticket status", "UPDATE tickets SET status = 'resolved' WHERE id = 100"),
    ("unknown ticket priority", "UPDATE tickets SET priority = 'p1' WHERE id = 100"),
    ("ticket status missing", "UPDATE tickets SET status = NULL WHERE id = 100"),
    (
        "ticket merged into itself",
        "UPDATE tickets SET merged_into = 101 WHERE id = 101",
    ),
    (
        "merged status without a target",
        "UPDATE tickets SET merged_into = NULL WHERE id = 101",
    ),
    (
        "merge target on an open ticket",
        "UPDATE tickets SET merged_into = 102 WHERE id = 100",
    ),
    (
        "merge target that does not exist",
        "UPDATE tickets SET merged_into = 999 WHERE id = 101",
    ),
    (
        "ticket about another customer's order",
        "UPDATE tickets SET order_id = 11 WHERE id = 100",
    ),
    (
        "refund on an order its ticket is not about",
        "INSERT INTO refunds VALUES (1001, 11, 100, 500)",
    ),
    (
        "refund through a ticket with no order",
        "INSERT INTO refunds VALUES (1002, 11, 102, 500)",
    ),
    ("refund of zero", "INSERT INTO refunds VALUES (1003, 10, 100, 0)"),
    (
        "audit row for a missing ticket",
        "INSERT INTO audit VALUES (5001, 999, 'update', '{}', '{}', '2026-09-05T00:00:00Z')",
    ),
    ("unknown audit action", "UPDATE audit SET action = 'delete' WHERE id = 5000"),
    ("deleting a customer who has orders", "DELETE FROM customers WHERE id = 2"),
    ("empty customer name", "UPDATE customers SET name = '' WHERE id = 1"),
    ("fractional order total", "UPDATE orders SET total_cents = 1.5 WHERE id = 10"),
    ("no refunded order status", "UPDATE orders SET status = 'refunded' WHERE id = 10"),
    (
        "changing the owner of an order with tickets",
        "UPDATE orders SET customer_id = 2 WHERE id = 10",
    ),
    (
        "removing the order from a ticket with refunds",
        "UPDATE tickets SET order_id = NULL WHERE id = 100",
    ),
    (
        "fractional refund amount",
        "UPDATE refunds SET amount_cents = 1.5 WHERE id = 1000",
    ),
    ("invalid audit JSON", "UPDATE audit SET after = 'not JSON' WHERE id = 5000"),
]


@pytest.mark.parametrize(
    ("reason", "statement"), REJECTED, ids=[case[0] for case in REJECTED]
)
def test_schema_rejects(world: sqlite3.Connection, reason: str, statement: str) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        world.execute(statement)
