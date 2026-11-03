"""update_ticket: audited, atomic, and truthful about rejections."""

import json
import sqlite3

import pytest

from caseops.db import open_world
from caseops.domain import update_ticket
from caseops.errors import DomainError, InvalidValue, NoChange, NotFound, TicketLocked
from caseops.seed import seed_world


@pytest.fixture
def world() -> sqlite3.Connection:
    connection = open_world()
    seed_world(connection)
    return connection


AUDIT = "SELECT * FROM audit ORDER BY id"


def test_update_changes_fields_and_writes_one_audit_row(
    world: sqlite3.Connection,
) -> None:
    result = update_ticket(world, 7, priority="high", category="shipping")
    assert (result["priority"], result["category"], result["status"]) == (
        "high",
        "shipping",
        "open",
    )
    [audit] = world.execute(AUDIT).fetchall()
    assert audit["ticket_id"] == 7
    assert audit["action"] == "update"
    assert json.loads(audit["before"]) == {"priority": "normal", "category": None}
    assert json.loads(audit["after"]) == {"priority": "high", "category": "shipping"}
    assert audit["at"] == "2026-09-15T12:00:00Z"


def test_audit_records_only_fields_that_changed(world: sqlite3.Connection) -> None:
    update_ticket(world, 7, status="open", priority="high")
    [audit] = world.execute(AUDIT).fetchall()
    assert json.loads(audit["after"]) == {"priority": "high"}


def test_each_successful_update_is_audited_separately(
    world: sqlite3.Connection,
) -> None:
    update_ticket(world, 7, priority="high")
    update_ticket(world, 7, status="pending")
    assert [row["ticket_id"] for row in world.execute(AUDIT).fetchall()] == [7, 7]


@pytest.mark.parametrize(
    ("ticket_id", "fields", "error"),
    [
        (999, {"priority": "high"}, NotFound),
        (6, {"priority": "high"}, TicketLocked),
        (11, {"status": "open"}, TicketLocked),
        (7, {"priority": "p1"}, InvalidValue),
        (7, {"category": "refunds"}, InvalidValue),
        (7, {"status": "merged"}, InvalidValue),
        (7, {}, NoChange),
        (7, {"priority": "normal"}, NoChange),
        (999, {"status": "merged"}, InvalidValue),
    ],
)
def test_rejections_change_nothing(
    world: sqlite3.Connection,
    ticket_id: int,
    fields: dict[str, str],
    error: type[DomainError],
) -> None:
    before = list(world.iterdump())
    with pytest.raises(error) as raised:
        update_ticket(world, ticket_id, **fields)
    assert raised.value.code == error.code
    assert raised.value.hint
    assert list(world.iterdump()) == before
    assert not world.in_transaction


def test_failure_after_the_update_rolls_it_back(world: sqlite3.Connection) -> None:
    world.execute(
        "CREATE TEMP TRIGGER fail_audit BEFORE INSERT ON audit BEGIN SELECT RAISE(ABORT, 'disk full'); END"
    )
    before = list(world.iterdump())
    with pytest.raises(sqlite3.IntegrityError, match="disk full"):
        update_ticket(world, 7, priority="high")
    assert list(world.iterdump()) == before


def test_error_codes_are_stable() -> None:
    assert {cls.code for cls in (NotFound, TicketLocked, InvalidValue, NoChange)} == {
        "not_found",
        "ticket_locked",
        "invalid_value",
        "no_change",
    }
