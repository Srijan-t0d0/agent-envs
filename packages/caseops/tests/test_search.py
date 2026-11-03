"""search_tickets: filters, stable cursor paging, literal text, plan uses index."""

import sqlite3
from typing import Any

import pytest

from caseops.db import open_world
from caseops.domain import search_tickets, update_ticket
from caseops.errors import InvalidValue
from caseops.seed import seed_world


@pytest.fixture
def world() -> sqlite3.Connection:
    connection = open_world()
    seed_world(connection)
    return connection


def ids(page: dict[str, object]) -> list[int]:
    tickets = page["tickets"]
    assert isinstance(tickets, list)
    return [ticket["id"] for ticket in tickets]


def next_cursor(page: dict[str, object]) -> str | None:
    cursor = page["next_cursor"]
    assert cursor is None or isinstance(cursor, str)
    return cursor


def all_ids(world: sqlite3.Connection, **filters: Any) -> list[int]:
    """Follow next_cursor until it runs out."""
    seen: list[int] = []
    cursor = None
    while True:
        page = search_tickets(world, cursor=cursor, **filters)
        seen += ids(page)
        cursor = next_cursor(page)
        if cursor is None:
            return seen


def test_first_page_is_lowest_ids_with_summary_fields(
    world: sqlite3.Connection,
) -> None:
    page = search_tickets(world, limit=3)
    assert ids(page) == [1, 2, 3]
    assert page["next_cursor"] == "3"
    tickets = page["tickets"]
    assert isinstance(tickets, list)
    assert tickets[0] == {
        "id": 1,
        "customer_id": 3,
        "order_id": 101,
        "subject": "Charged twice",
        "status": "open",
        "priority": "normal",
        "category": None,
        "created_at": tickets[0]["created_at"],
    }


def test_paging_returns_every_ticket_exactly_once(world: sqlite3.Connection) -> None:
    every = [row[0] for row in world.execute("SELECT id FROM tickets ORDER BY id")]
    assert all_ids(world, limit=7) == every


def test_order_does_not_depend_on_luck(world: sqlite3.Connection) -> None:
    # Without ORDER BY, SQLite may return rows in any order.
    # This pragma flips that order, so a missing ORDER BY shows up.
    world.execute("PRAGMA reverse_unordered_selects = ON")
    every = [row[0] for row in world.execute("SELECT id FROM tickets ORDER BY id")]
    assert all_ids(world, limit=7) == every
    assert all_ids(world, customer_id=4) == [2, 9, 11]


def test_last_page_has_no_cursor_even_when_it_is_full(
    world: sqlite3.Connection,
) -> None:
    # 200 tickets, 50 per page: page 4 is full and must still be the last.
    pages = 0
    cursor = None
    while True:
        page = search_tickets(world, limit=50, cursor=cursor)
        assert ids(page)
        pages += 1
        cursor = next_cursor(page)
        if cursor is None:
            break
    assert pages == 4


def test_closing_tickets_while_paging_skips_nothing(world: sqlite3.Connection) -> None:
    expected = all_ids(world, status="open")
    seen: list[int] = []
    cursor = None
    while True:
        page = search_tickets(world, status="open", limit=5, cursor=cursor)
        seen += ids(page)
        for ticket_id in ids(page):
            update_ticket(world, ticket_id, status="pending")
        cursor = next_cursor(page)
        if cursor is None:
            break
    assert seen == expected


@pytest.mark.parametrize(
    ("filters", "expected"),
    [
        ({"customer_id": 4}, [2, 9, 11]),
        ({"customer_id": 1, "status": "pending"}, [12]),
        ({"text": "CHARGED"}, [1]),
        ({"text": "crushed"}, [7]),
        ({"text": "down", "status": "open"}, []),
        ({"customer_id": 999}, []),
    ],
)
def test_filters_combine(
    world: sqlite3.Connection, filters: dict[str, Any], expected: list[int]
) -> None:
    assert all_ids(world, **filters) == expected


def test_text_matches_body_as_well_as_subject(world: sqlite3.Connection) -> None:
    # "Checkout down" says "cannot pay" only in its body.
    assert 12 in all_ids(world, text="cannot pay")


@pytest.mark.parametrize("text", ["_", "%", "\\", "100%", "a_b"])
def test_wildcard_characters_are_literal(world: sqlite3.Connection, text: str) -> None:
    assert all_ids(world, text=text) == []


def test_literal_wildcard_still_matches_itself(world: sqlite3.Connection) -> None:
    world.execute("UPDATE tickets SET body = 'Got 100% off_code' WHERE id = 3")
    assert all_ids(world, text="100%") == [3]
    assert all_ids(world, text="f_c") == [3]
    assert all_ids(world, text="100%_") == []


@pytest.mark.parametrize(
    "filters",
    [
        {"status": "closed "},
        {"status": "Open"},
        {"limit": 0},
        {"limit": 51},
        {"cursor": "abc"},
        {"cursor": "-1"},
        {"cursor": ""},
        {"cursor": "²"},
        {"text": ""},
        {"text": "   "},
    ],
)
def test_bad_arguments_are_rejected_with_a_hint(
    world: sqlite3.Connection, filters: dict[str, Any]
) -> None:
    with pytest.raises(InvalidValue) as raised:
        search_tickets(world, **filters)
    assert raised.value.hint


def test_search_writes_nothing(world: sqlite3.Connection) -> None:
    before = list(world.iterdump())
    all_ids(world, text="order", limit=2)
    assert list(world.iterdump()) == before


def test_customer_filter_uses_the_customer_index(world: sqlite3.Connection) -> None:
    plan = world.execute(
        "EXPLAIN QUERY PLAN SELECT * FROM tickets"
        " WHERE customer_id = ? AND id > ? ORDER BY id",
        (1, 0),
    ).fetchall()
    assert any("tickets_by_customer" in row["detail"] for row in plan)
