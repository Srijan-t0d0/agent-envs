"""Properties of the seeded CaseOps world."""

import hashlib
import os
import re
import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import timedelta
from pathlib import Path

import pytest

from caseops.db import open_world
from caseops.policy import POLICY_TEXT, SLA_HOURS, is_overdue
from caseops.seed import TASK_CLOCK, TICKET_COUNT, seed_world
from caseops.times import format_utc, parse_utc

UTC_TEXT = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")


def seeded(seed: int = 0) -> sqlite3.Connection:
    connection = open_world()
    seed_world(connection, seed)
    return connection


def dump(connection: sqlite3.Connection) -> list[str]:
    return list(connection.iterdump())


def scenario_rows(connection: sqlite3.Connection) -> list[tuple[object, ...]]:
    return [
        tuple(row)
        for table in ("customers", "orders", "tickets")
        for row in connection.execute(
            f"SELECT * FROM {table} WHERE id < 1000 ORDER BY id"
        )
    ]


@pytest.fixture
def world() -> sqlite3.Connection:
    return seeded()


def test_exact_scenario(world: sqlite3.Connection) -> None:
    assert [
        tuple(row)
        for row in world.execute("SELECT * FROM customers WHERE id < 1000 ORDER BY id")
    ] == [
        (1, "Asha Rao", "asha.rao@example.com", "premium"),
        (2, "Asha Rau", "asha.rau@example.com", "standard"),
        (3, "Ben Okafor", "ben.okafor@example.com", "standard"),
        (4, "Chen Wei", "chen.wei@example.com", "premium"),
    ]
    assert [
        tuple(row)
        for row in world.execute("SELECT * FROM orders WHERE id < 1000 ORDER BY id")
    ] == [
        (101, 3, 4999, "delivered", format_utc(TASK_CLOCK - timedelta(days=10))),
        (102, 4, 25000, "delivered", format_utc(TASK_CLOCK - timedelta(days=12))),
        (103, 1, 8900, "shipped", format_utc(TASK_CLOCK - timedelta(days=9))),
        (104, 2, 8900, "shipped", format_utc(TASK_CLOCK - timedelta(days=9))),
    ]
    expected = [
        (1, 3, 101, "Charged twice", "open", "normal", None, timedelta(days=1)),
        (2, 4, 102, "Refund request", "open", "normal", None, timedelta(days=1)),
        (
            3,
            1,
            103,
            "Where is my order?",
            "open",
            "normal",
            "shipping",
            timedelta(days=2),
        ),
        (4, 1, 103, "Order still missing", "open", "normal", None, timedelta(days=1)),
        (5, 2, 104, "Where is my order?", "open", "normal", None, timedelta(days=1)),
        (6, 1, 103, "Order late", "closed", "normal", "shipping", timedelta(days=8)),
        (7, 3, 101, "Box arrived crushed", "open", "normal", None, timedelta(hours=2)),
        (8, 3, None, "Cannot log in", "open", "normal", "account", timedelta(hours=72)),
        (
            9,
            4,
            None,
            "App crashes",
            "open",
            "normal",
            "technical",
            timedelta(hours=72, minutes=1),
        ),
        (
            10,
            2,
            None,
            "Invoice copy",
            "open",
            "normal",
            "billing",
            timedelta(hours=71, minutes=59),
        ),
        (11, 4, None, "Old question", "closed", "low", "account", timedelta(days=30)),
        (
            12,
            1,
            None,
            "Checkout down",
            "pending",
            "urgent",
            "technical",
            timedelta(hours=4, minutes=1),
        ),
    ]
    actual = world.execute(
        "SELECT id, customer_id, order_id, subject, status, priority, category, created_at "
        "FROM tickets WHERE id < 1000 ORDER BY id"
    )
    assert [tuple(row) for row in actual] == [
        (*row[:-1], format_utc(TASK_CLOCK - row[-1])) for row in expected
    ]
    assert all(row[0].strip() for row in world.execute("SELECT body FROM tickets"))
    assert (
        world.execute(
            "SELECT count(*) FROM tickets WHERE merged_into IS NOT NULL"
        ).fetchone()[0]
        == 0
    )


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_background_rules(seed: int) -> None:
    world = seeded(seed)
    for table in ("customers", "orders", "tickets"):
        ids = [
            row[0]
            for row in world.execute(
                f"SELECT id FROM {table} WHERE id >= 1000 ORDER BY id"
            )
        ]
        assert ids == list(range(1000, 1000 + len(ids)))
    for customer in world.execute("SELECT * FROM customers WHERE id >= 1000"):
        assert not {"Asha", "Rao", "Rau"}.intersection(customer["name"].split())
        assert str(customer["id"]) in customer["email"]
        assert (
            world.execute(
                "SELECT count(*) FROM orders WHERE customer_id = ?", (customer["id"],)
            ).fetchone()[0]
            <= 3
        )
    for order in world.execute("SELECT * FROM orders WHERE id >= 1000"):
        assert order["total_cents"] > 0
        assert (
            TASK_CLOCK - timedelta(days=60)
            <= parse_utc(order["placed_at"])
            <= TASK_CLOCK
        )
    for ticket in world.execute("SELECT * FROM tickets WHERE id >= 1000"):
        age = TASK_CLOCK - parse_utc(ticket["created_at"])
        limit = (
            timedelta(days=60)
            if ticket["status"] == "closed"
            else timedelta(hours=SLA_HOURS[ticket["priority"]] - 1)
        )
        assert timedelta(0) <= age <= limit
    assert not world.execute("PRAGMA foreign_key_check").fetchall()


def test_seed_is_committed(tmp_path: Path) -> None:
    path = str(tmp_path / "world.sqlite")
    connection = open_world(path)
    seed_world(connection)
    connection.close()
    with sqlite3.connect(path) as reopened:
        assert reopened.execute("SELECT count(*) FROM tickets").fetchone()[0] == 200
        assert reopened.execute("SELECT count(*) FROM world_meta").fetchone()[0] == 4


def test_seed_from_command_line(tmp_path: Path) -> None:
    path = tmp_path / "world.sqlite"
    subprocess.run([sys.executable, "-m", "caseops.seed", str(path)], check=True)
    assert path.is_file()
    with closing(sqlite3.connect(path)) as connection:
        assert (
            connection.execute("SELECT count(*) FROM tickets").fetchone()[0]
            == TICKET_COUNT
        )
        assert (
            connection.execute(
                "SELECT value FROM world_meta WHERE key = 'seed'"
            ).fetchone()[0]
            == "0"
        )


def test_same_seed_gives_identical_world() -> None:
    assert dump(seeded(7)) == dump(seeded(7))


def test_other_seed_changes_background_but_not_scenario() -> None:
    first, second = seeded(0), seeded(1)
    assert dump(first) != dump(second)
    assert scenario_rows(first) == scenario_rows(second)


def test_world_does_not_depend_on_string_hashing() -> None:
    script = (
        "import hashlib; from caseops.db import open_world; from caseops.seed import seed_world;"
        "c = open_world(); seed_world(c, 3);"
        "print(hashlib.sha256('\\n'.join(c.iterdump()).encode()).hexdigest())"
    )
    digests = {
        subprocess.run(
            [sys.executable, "-c", script],
            env={**os.environ, "PYTHONHASHSEED": hash_seed},
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        for hash_seed in ("1", "2")
    }
    expected = hashlib.sha256("\n".join(dump(seeded(3))).encode()).hexdigest() + "\n"
    assert digests == {expected}


def test_world_size(world: sqlite3.Connection) -> None:
    assert world.execute("SELECT count(*) FROM tickets").fetchone()[0] == TICKET_COUNT
    assert world.execute("SELECT count(*) FROM customers").fetchone()[0] == 40


def test_world_meta(world: sqlite3.Connection) -> None:
    meta = dict(world.execute("SELECT key, value FROM world_meta").fetchall())
    assert meta == {
        "task_clock": "2026-09-15T12:00:00Z",
        "seed": "0",
        "seed_version": "1",
        "policy": POLICY_TEXT,
    }


def test_timestamps_are_utc_text_and_not_after_the_clock(
    world: sqlite3.Connection,
) -> None:
    stamps = [row[0] for row in world.execute("SELECT placed_at FROM orders")]
    stamps += [row[0] for row in world.execute("SELECT created_at FROM tickets")]
    assert all(UTC_TEXT.fullmatch(stamp) for stamp in stamps)
    assert all(parse_utc(stamp) <= TASK_CLOCK for stamp in stamps)


def test_tickets_are_not_older_than_their_order(world: sqlite3.Connection) -> None:
    rows = world.execute(
        "SELECT t.id, t.created_at, o.placed_at FROM tickets t JOIN orders o ON o.id = t.order_id"
    ).fetchall()
    assert rows
    assert all(parse_utc(created) >= parse_utc(placed) for _, created, placed in rows)


def test_distractor_customers(world: sqlite3.Connection) -> None:
    names = [row[0] for row in world.execute("SELECT name FROM customers")]
    assert names.count("Asha Rao") == 1
    assert names.count("Asha Rau") == 1


def test_merge_scenario(world: sqlite3.Connection) -> None:
    tickets = {
        row["id"]: row
        for row in world.execute("SELECT * FROM tickets WHERE id IN (3, 4, 5, 6)")
    }
    assert (tickets[3]["customer_id"], tickets[4]["customer_id"]) == (1, 1)
    assert tickets[3]["created_at"] < tickets[4]["created_at"]
    assert tickets[5]["customer_id"] == 2
    assert tickets[6]["status"] == "closed"


def test_refund_scenarios(world: sqlite3.Connection) -> None:
    small = world.execute("SELECT total_cents FROM orders WHERE id = 101").fetchone()[0]
    large = world.execute("SELECT total_cents FROM orders WHERE id = 102").fetchone()[0]
    assert small <= 10_000 < large
    assert world.execute("SELECT count(*) FROM refunds").fetchone()[0] == 0


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_only_scenario_tickets_are_overdue(seed: int) -> None:
    world = seeded(seed)
    overdue = {
        row["id"]
        for row in world.execute("SELECT id, status, priority, created_at FROM tickets")
        if is_overdue(
            row["status"], row["priority"], parse_utc(row["created_at"]), TASK_CLOCK
        )
    }
    assert overdue == {9, 12}
