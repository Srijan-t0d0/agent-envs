"""merge_tickets: same customer, editable tickets, no merge chains, audited."""

import json
import sqlite3

import pytest

from caseops.db import open_world
from caseops.domain import issue_refund, merge_tickets, update_ticket
from caseops.errors import (
    CannotMerge,
    DomainError,
    InvalidValue,
    NotFound,
    TicketLocked,
)
from caseops.seed import seed_world


@pytest.fixture
def world() -> sqlite3.Connection:
    connection = open_world()
    seed_world(connection)
    return connection


def link(connection: sqlite3.Connection, ticket_id: int) -> tuple[object, ...]:
    row = connection.execute(
        "SELECT status, merged_into FROM tickets WHERE id = ?", (ticket_id,)
    ).fetchone()
    return tuple(row)


def test_duplicate_is_merged_into_target(world: sqlite3.Connection) -> None:
    result = merge_tickets(world, 4, 3)
    assert (result["id"], result["status"], result["merged_into"]) == (4, "merged", 3)
    assert link(world, 4) == ("merged", 3)
    assert link(world, 3) == ("open", None)


def test_merge_writes_one_audit_row_for_the_duplicate(
    world: sqlite3.Connection,
) -> None:
    merge_tickets(world, 4, 3)
    [audit] = world.execute("SELECT * FROM audit").fetchall()
    assert (audit["ticket_id"], audit["action"]) == (4, "merge")
    assert json.loads(audit["before"]) == {"merged_into": None, "status": "open"}
    assert json.loads(audit["after"]) == {"merged_into": 3, "status": "merged"}


def test_tickets_already_merged_into_the_duplicate_follow_it(
    world: sqlite3.Connection,
) -> None:
    merge_tickets(world, 4, 3)
    merge_tickets(world, 3, 12)
    assert link(world, 3) == ("merged", 12)
    assert link(world, 4) == ("merged", 12)
    rows = world.execute(
        "SELECT ticket_id, before, after FROM audit WHERE action = 'merge' AND ticket_id = 4"
        " ORDER BY id"
    ).fetchall()
    assert json.loads(rows[-1]["before"]) == {"merged_into": 3}
    assert json.loads(rows[-1]["after"]) == {"merged_into": 12}


def test_no_ticket_points_at_a_merged_ticket(world: sqlite3.Connection) -> None:
    merge_tickets(world, 4, 3)
    merge_tickets(world, 3, 12)
    chained = world.execute(
        "SELECT child.id FROM tickets AS child JOIN tickets AS parent"
        " ON child.merged_into = parent.id WHERE parent.status = 'merged'"
    ).fetchall()
    assert chained == []


def test_merged_ticket_rejects_updates_and_refunds(world: sqlite3.Connection) -> None:
    merge_tickets(world, 4, 3)
    with pytest.raises(TicketLocked):
        update_ticket(world, 4, priority="high")
    with pytest.raises(TicketLocked):
        issue_refund(world, 4, 100)


@pytest.mark.parametrize(
    ("duplicate_id", "target_id", "error"),
    [
        (3, 3, InvalidValue),
        (999, 3, NotFound),
        (4, 999, NotFound),
        (4, 6, TicketLocked),
        (6, 3, TicketLocked),
        (5, 3, CannotMerge),
        (3, 5, CannotMerge),
    ],
)
def test_rejections_change_nothing(
    world: sqlite3.Connection,
    duplicate_id: int,
    target_id: int,
    error: type[DomainError],
) -> None:
    before = list(world.iterdump())
    with pytest.raises(error) as raised:
        merge_tickets(world, duplicate_id, target_id)
    assert raised.value.code == error.code
    assert raised.value.hint
    assert list(world.iterdump()) == before
    assert not world.in_transaction


def test_cannot_merge_a_ticket_twice(world: sqlite3.Connection) -> None:
    merge_tickets(world, 4, 3)
    with pytest.raises(TicketLocked):
        merge_tickets(world, 4, 12)


def test_failed_child_audit_rolls_back_entire_merge(world: sqlite3.Connection) -> None:
    merge_tickets(world, 4, 3)
    world.execute(
        "CREATE TEMP TRIGGER fail_child_audit BEFORE INSERT ON audit "
        "WHEN NEW.ticket_id = 4 BEGIN SELECT RAISE(ABORT, 'disk full'); END"
    )
    before = list(world.iterdump())
    with pytest.raises(sqlite3.IntegrityError, match="disk full"):
        merge_tickets(world, 3, 12)
    assert list(world.iterdump()) == before
    assert not world.in_transaction


def test_cannot_merge_code_is_stable() -> None:
    assert CannotMerge.code == "cannot_merge"
