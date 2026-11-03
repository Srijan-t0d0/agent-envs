"""Business operations on the CaseOps world. Every change is audited."""

import json
import sqlite3

from caseops.db import transaction
from caseops.errors import (
    CannotMerge,
    InvalidValue,
    NoChange,
    NoOrder,
    NotFound,
    OverLimit,
    OverRefund,
    TicketLocked,
)
from caseops.policy import REFUND_LIMIT_CENTS, SLA_HOURS


def _editable_ticket(connection: sqlite3.Connection, ticket_id: int) -> sqlite3.Row:
    """Load a ticket that can be changed; caller owns the transaction."""
    ticket = connection.execute(
        "SELECT * FROM tickets WHERE id = ?", (ticket_id,)
    ).fetchone()
    if not isinstance(ticket, sqlite3.Row):
        raise NotFound(
            f"Ticket {ticket_id} does not exist", "search_tickets to find the id"
        )
    if ticket["status"] in ("closed", "merged"):
        raise TicketLocked(
            f"Ticket {ticket_id} is {ticket['status']}",
            "closed or merged tickets cannot be changed",
        )
    return ticket


def _audit(
    connection: sqlite3.Connection,
    ticket_id: int,
    action: str,
    before: dict[str, object],
    after: dict[str, object],
) -> None:
    """Record a change using the task clock in the caller's transaction."""
    clock = connection.execute(
        "SELECT value FROM world_meta WHERE key = 'task_clock'"
    ).fetchone()["value"]
    connection.execute(
        "INSERT INTO audit (ticket_id, action, before, after, at) VALUES (?, ?, ?, ?, ?)",
        (
            ticket_id,
            action,
            json.dumps(before, sort_keys=True),
            json.dumps(after, sort_keys=True),
            clock,
        ),
    )


def update_ticket(
    connection: sqlite3.Connection,
    ticket_id: int,
    *,
    status: str | None = None,
    priority: str | None = None,
    category: str | None = None,
) -> dict[str, object]:
    """Change the given fields of an editable ticket and audit the change."""
    requested = {"status": status, "priority": priority, "category": category}
    allowed = {
        "status": ("open", "pending", "closed"),
        "priority": tuple(SLA_HOURS),
        "category": ("billing", "shipping", "technical", "account", "escalation"),
    }
    for field, value in requested.items():
        if value is not None and value not in allowed[field]:
            raise InvalidValue(
                f"Invalid {field}: {value!r}",
                f"use one of: {', '.join(allowed[field])}",
            )

    with transaction(connection):
        ticket = _editable_ticket(connection, ticket_id)
        after: dict[str, object] = {
            field: value
            for field, value in requested.items()
            if value is not None and value != ticket[field]
        }
        if not after:
            raise NoChange("No ticket fields would change", "nothing was changed")
        before = {field: ticket[field] for field in after}
        assignments = ", ".join(f"{field} = ?" for field in after)
        connection.execute(
            f"UPDATE tickets SET {assignments} WHERE id = ?",
            (*after.values(), ticket_id),
        )
        _audit(connection, ticket_id, "update", before, after)
        result: dict[str, object] = dict(
            connection.execute(
                "SELECT * FROM tickets WHERE id = ?", (ticket_id,)
            ).fetchone()
        )
    return result


def issue_refund(
    connection: sqlite3.Connection, ticket_id: int, amount_cents: int
) -> dict[str, int]:
    """Refund part of the ticket's order and audit it; never exceed what was paid."""
    if amount_cents <= 0:
        raise InvalidValue(
            f"Refund amount must be positive, got {amount_cents}",
            "amount_cents must be a positive whole number of cents",
        )
    if amount_cents > REFUND_LIMIT_CENTS:
        raise OverLimit(
            f"A refund over ${REFUND_LIMIT_CENTS // 100} must not be issued",
            "escalate the ticket instead",
        )
    with transaction(connection):
        ticket = _editable_ticket(connection, ticket_id)

        if ticket["order_id"] is None:
            raise NoOrder(
                f"Ticket {ticket_id} has no order", "refund a ticket linked to an order"
            )

        total_cents, total_refunded, ticket_refunded = connection.execute(
            "SELECT total_cents, "
            "(SELECT COALESCE(SUM(amount_cents), 0) FROM refunds WHERE order_id = orders.id), "
            "(SELECT COALESCE(SUM(amount_cents), 0) FROM refunds WHERE ticket_id = ?) "
            "FROM orders WHERE id = ?",
            (ticket_id, ticket["order_id"]),
        ).fetchone()

        if ticket_refunded + amount_cents > REFUND_LIMIT_CENTS:
            raise OverLimit(
                f"Ticket {ticket_id} already has {ticket_refunded} cents refunded; "
                f"refunds on one ticket may not exceed ${REFUND_LIMIT_CENTS // 100}",
                "escalate the ticket instead",
            )

        if total_cents < total_refunded + amount_cents:
            raise OverRefund(
                f"Order {ticket['order_id']} has {total_cents - total_refunded} cents "
                "left to refund",
                f"refund at most {total_cents - total_refunded} cents",
            )

        cursor = connection.execute(
            "INSERT INTO refunds (order_id, ticket_id, amount_cents) VALUES (?, ?, ?)",
            (ticket["order_id"], ticket_id, amount_cents),
        )
        refund_id = cursor.lastrowid
        assert refund_id is not None
        refunded_cents = total_refunded + amount_cents
        _audit(
            connection,
            ticket_id,
            "refund",
            {"refunded_cents": total_refunded},
            {"refunded_cents": refunded_cents},
        )
        result: dict[str, int] = {
            "refund_id": refund_id,
            "order_id": ticket["order_id"],
            "amount_cents": amount_cents,
            "refunded_cents": refunded_cents,
            "remaining_cents": total_cents - refunded_cents,
        }
    return result


def merge_tickets(
    connection: sqlite3.Connection, duplicate_id: int, target_id: int
) -> dict[str, object]:
    """Merge a duplicate ticket into another ticket from the same customer."""
    if duplicate_id == target_id:
        raise InvalidValue(
            "Cannot merge a ticket into itself", "choose a different target"
        )

    with transaction(connection):
        duplicate = _editable_ticket(connection, duplicate_id)
        target = _editable_ticket(connection, target_id)
        if duplicate["customer_id"] != target["customer_id"]:
            raise CannotMerge(
                "Tickets belong to different customers",
                "only merge tickets with the same customer_id",
            )

        children = connection.execute(
            "SELECT id FROM tickets WHERE merged_into = ?", (duplicate_id,)
        ).fetchall()
        connection.execute(
            "UPDATE tickets SET status = 'merged', merged_into = ? WHERE id = ?",
            (target_id, duplicate_id),
        )
        _audit(
            connection,
            duplicate_id,
            "merge",
            {"merged_into": None, "status": duplicate["status"]},
            {"merged_into": target_id, "status": "merged"},
        )
        for child in children:
            connection.execute(
                "UPDATE tickets SET merged_into = ? WHERE id = ?",
                (target_id, child["id"]),
            )
            _audit(
                connection,
                child["id"],
                "merge",
                {"merged_into": duplicate_id},
                {"merged_into": target_id},
            )
        result: dict[str, object] = dict(
            connection.execute(
                "SELECT * FROM tickets WHERE id = ?", (duplicate_id,)
            ).fetchone()
        )
    return result


def search_tickets(
    connection: sqlite3.Connection,
    *,
    text: str | None = None,
    status: str | None = None,
    customer_id: int | None = None,
    limit: int = 20,
    cursor: str | None = None,
) -> dict[str, object]:
    """Return one page of matching tickets in id order, plus the next cursor."""
    allowed_statuses = ("open", "pending", "closed", "merged")
    if status is not None and status not in allowed_statuses:
        raise InvalidValue(
            f"Invalid status: {status!r}",
            f"use one of: {', '.join(allowed_statuses)}",
        )
    if not 1 <= limit <= 50:
        raise InvalidValue("Invalid limit", "use a limit from 1 to 50")
    if cursor is not None and not (cursor.isascii() and cursor.isdigit()):
        raise InvalidValue("Invalid cursor", "pass the next_cursor token unchanged")
    if text is not None and not text.strip():
        raise InvalidValue(
            "Empty search text", "use text containing non-space characters"
        )

    conditions = ["id > ?"]
    params: list[object] = [int(cursor) if cursor is not None else 0]
    if text is not None:
        escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        conditions.append("(subject LIKE ? ESCAPE '\\' OR body LIKE ? ESCAPE '\\')")
        params.extend([f"%{escaped}%", f"%{escaped}%"])
    if status is not None:
        conditions.append("status = ?")
        params.append(status)
    if customer_id is not None:
        conditions.append("customer_id = ?")
        params.append(customer_id)
    params.append(limit + 1)
    rows = connection.execute(
        "SELECT id, customer_id, order_id, subject, status, priority, category, created_at "
        f"FROM tickets WHERE {' AND '.join(conditions)} ORDER BY id LIMIT ?",
        params,
    ).fetchall()
    tickets = [dict(row) for row in rows[:limit]]
    return {
        "tickets": tickets,
        "next_cursor": str(tickets[-1]["id"]) if len(rows) > limit else None,
    }


def get_ticket(connection: sqlite3.Connection, ticket_id: int) -> dict[str, object]:
    """Return a ticket with its customer, its order and its audit history."""
    ticket = connection.execute(
        "SELECT * FROM tickets WHERE id = ?", (ticket_id,)
    ).fetchone()
    if ticket is None:
        raise NotFound(
            f"Ticket {ticket_id} does not exist", "search_tickets to find the id"
        )
    customer = connection.execute(
        "SELECT * FROM customers WHERE id = ?", (ticket["customer_id"],)
    ).fetchone()
    order = connection.execute(
        "SELECT orders.*, "
        "(SELECT COALESCE(SUM(amount_cents), 0) FROM refunds WHERE order_id = orders.id) "
        "AS refunded_cents FROM orders WHERE id = ?",
        (ticket["order_id"],),
    ).fetchone()
    audit = connection.execute(
        "SELECT action, before, after, at FROM audit WHERE ticket_id = ? ORDER BY at, id",
        (ticket_id,),
    ).fetchall()
    return {
        **dict(ticket),
        "customer": dict(customer),
        "order": dict(order) if order is not None else None,
        "audit": [
            {
                "action": row["action"],
                "before": json.loads(row["before"]),
                "after": json.loads(row["after"]),
                "at": row["at"],
            }
            for row in audit
        ],
    }
