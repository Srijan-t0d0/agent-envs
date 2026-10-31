"""Transaction boundaries and write locking."""

import sqlite3
from pathlib import Path

import pytest

from caseops.db import open_world, transaction


class Boom(Exception):
    pass


def priority_of(connection: sqlite3.Connection, ticket_id: int) -> str:
    row = connection.execute(
        "SELECT priority FROM tickets WHERE id = ?", (ticket_id,)
    ).fetchone()
    return str(row[0])


@pytest.fixture
def world() -> sqlite3.Connection:
    connection = open_world()
    connection.executescript(
        """
        INSERT INTO customers VALUES (1, 'Ben Okafor', 'ben@example.com', 'standard');
        INSERT INTO tickets VALUES (1, 1, NULL, 'Hi', 'Hello', 'open', 'low', NULL, NULL,
                                    '2026-09-15T10:00:00Z');
        """
    )
    return connection


def test_no_transaction_is_left_open(world: sqlite3.Connection) -> None:
    assert not world.in_transaction


def test_plain_statements_do_not_open_a_transaction(world: sqlite3.Connection) -> None:
    world.execute("UPDATE tickets SET priority = 'high' WHERE id = 1")
    assert not world.in_transaction
    with transaction(world):
        world.execute("UPDATE tickets SET priority = 'urgent' WHERE id = 1")


def test_commits_on_success(world: sqlite3.Connection) -> None:
    with transaction(world):
        world.execute("UPDATE tickets SET priority = 'high' WHERE id = 1")
        assert world.in_transaction
    assert not world.in_transaction
    assert priority_of(world, 1) == "high"


def test_rolls_back_and_reraises(world: sqlite3.Connection) -> None:
    with pytest.raises(Boom), transaction(world):
        world.execute("UPDATE tickets SET priority = 'high' WHERE id = 1")
        raise Boom
    assert not world.in_transaction
    assert priority_of(world, 1) == "low"


def test_rolls_back_earlier_writes_when_a_later_one_fails(
    world: sqlite3.Connection,
) -> None:
    with pytest.raises(sqlite3.IntegrityError), transaction(world):
        world.execute("UPDATE tickets SET priority = 'high' WHERE id = 1")
        world.execute("UPDATE tickets SET status = 'resolved' WHERE id = 1")
    assert priority_of(world, 1) == "low"


def test_changes_are_visible_to_other_connections_after_commit(tmp_path: Path) -> None:
    path = str(tmp_path / "world.db")
    writer = open_world(path)
    with transaction(writer):
        writer.execute(
            "INSERT INTO customers VALUES (1, 'Ben', 'ben@example.com', 'standard')"
        )
    reader = sqlite3.connect(path)
    assert reader.execute("SELECT count(*) FROM customers").fetchone()[0] == 1


def test_second_writer_waits_at_begin(tmp_path: Path) -> None:
    path = str(tmp_path / "world.db")
    first = open_world(path)
    second = sqlite3.connect(path, autocommit=True, timeout=0)
    with transaction(first), pytest.raises(sqlite3.OperationalError, match="locked"):
        second.execute("BEGIN IMMEDIATE")
    second.execute("BEGIN IMMEDIATE")
    second.execute("ROLLBACK")


def test_failed_begin_preserves_lock_error(tmp_path: Path) -> None:
    path = str(tmp_path / "world.db")
    first = open_world(path)
    second = sqlite3.connect(path, autocommit=True, timeout=0)
    with transaction(first):
        with (
            pytest.raises(sqlite3.OperationalError, match="locked"),
            transaction(second),
        ):
            pytest.fail("A second writer must not enter the transaction")
        assert not second.in_transaction
