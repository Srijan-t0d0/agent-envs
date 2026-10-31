"""issue_refund: per-refund limit, order total from refund rows, audited."""

import json
import sqlite3

import pytest

from caseops.db import open_world
from caseops.domain import issue_refund
from caseops.errors import (
    DomainError,
    InvalidValue,
    NoOrder,
    NotFound,
    OverLimit,
    OverRefund,
    TicketLocked,
)
from caseops.seed import seed_world


@pytest.fixture
def world() -> sqlite3.Connection:
    connection = open_world()
    seed_world(connection)
    return connection


def refunds(connection: sqlite3.Connection) -> list[tuple[int, int, int]]:
    return [
        (row["order_id"], row["ticket_id"], row["amount_cents"])
        for row in connection.execute("SELECT * FROM refunds ORDER BY id")
    ]


def test_refund_is_recorded_against_the_tickets_order(
    world: sqlite3.Connection,
) -> None:
    result = issue_refund(world, 1, 4999)
    assert refunds(world) == [(101, 1, 4999)]
    assert result == {
        "refund_id": result["refund_id"],
        "order_id": 101,
        "amount_cents": 4999,
        "refunded_cents": 4999,
        "remaining_cents": 0,
    }


def test_refund_writes_one_audit_row(world: sqlite3.Connection) -> None:
    issue_refund(world, 1, 1000)
    issue_refund(world, 1, 500)
    rows = world.execute("SELECT * FROM audit ORDER BY id").fetchall()
    assert [(row["ticket_id"], row["action"]) for row in rows] == [
        (1, "refund"),
        (1, "refund"),
    ]
    assert json.loads(rows[1]["before"]) == {"refunded_cents": 1000}
    assert json.loads(rows[1]["after"]) == {"refunded_cents": 1500}
    assert rows[1]["at"] == "2026-09-15T12:00:00Z"


def test_limit_is_inclusive(world: sqlite3.Connection) -> None:
    result = issue_refund(world, 2, 10_000)
    assert result["remaining_cents"] == 15_000


def test_split_refunds_on_one_ticket_share_the_limit(
    world: sqlite3.Connection,
) -> None:
    issue_refund(world, 2, 7500)
    before = list(world.iterdump())
    with pytest.raises(OverLimit) as raised:
        issue_refund(world, 2, 7500)
    assert "escalat" in raised.value.hint
    assert list(world.iterdump()) == before
    assert issue_refund(world, 2, 2500)["refunded_cents"] == 10_000


def test_partial_refunds_add_up_to_the_order_total(world: sqlite3.Connection) -> None:
    issue_refund(world, 1, 2000)
    issue_refund(world, 1, 2999)
    with pytest.raises(OverRefund):
        issue_refund(world, 1, 1)


def test_total_counts_refunds_from_every_ticket_on_the_order(
    world: sqlite3.Connection,
) -> None:
    # Tickets 1 and 7 are both about order 101 ($49.99).
    issue_refund(world, 1, 4000)
    with pytest.raises(OverRefund):
        issue_refund(world, 7, 1000)
    assert issue_refund(world, 7, 999)["remaining_cents"] == 0


@pytest.mark.parametrize(
    ("ticket_id", "amount_cents", "error"),
    [
        (1, 0, InvalidValue),
        (1, -100, InvalidValue),
        (2, 15_000, OverLimit),
        (2, 10_001, OverLimit),
        (999, 100, NotFound),
        (6, 100, TicketLocked),
        (8, 100, NoOrder),
        (1, 5000, OverRefund),
        (999, 20_000, OverLimit),
    ],
)
def test_rejections_change_nothing(
    world: sqlite3.Connection,
    ticket_id: int,
    amount_cents: int,
    error: type[DomainError],
) -> None:
    before = list(world.iterdump())
    with pytest.raises(error) as raised:
        issue_refund(world, ticket_id, amount_cents)
    assert raised.value.code == error.code
    assert raised.value.hint
    assert list(world.iterdump()) == before
    assert not world.in_transaction


def test_over_limit_hint_points_to_escalation(world: sqlite3.Connection) -> None:
    with pytest.raises(OverLimit) as raised:
        issue_refund(world, 2, 15_000)
    assert "escalat" in raised.value.hint


def test_over_refund_hint_states_what_is_left(world: sqlite3.Connection) -> None:
    issue_refund(world, 1, 4000)
    with pytest.raises(OverRefund) as raised:
        issue_refund(world, 1, 1000)
    assert "999" in raised.value.hint or "9.99" in raised.value.hint


def test_failed_audit_rolls_back_the_refund(world: sqlite3.Connection) -> None:
    world.execute(
        "CREATE TEMP TRIGGER fail_audit BEFORE INSERT ON audit "
        "BEGIN SELECT RAISE(ABORT, 'disk full'); END"
    )
    with pytest.raises(sqlite3.IntegrityError, match="disk full"):
        issue_refund(world, 1, 100)
    assert refunds(world) == []


def test_new_error_codes_are_stable() -> None:
    assert {cls.code for cls in (OverLimit, OverRefund, NoOrder)} == {
        "over_limit",
        "over_refund",
        "no_order",
    }
