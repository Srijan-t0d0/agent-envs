"""Business operations on the CaseOps world. Every change is audited."""

import json
import sqlite3

from caseops.db import transaction
from caseops.errors import InvalidValue, NoChange, NotFound, TicketLocked
from caseops.policy import SLA_HOURS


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
        ticket = connection.execute(
            "SELECT * FROM tickets WHERE id = ?", (ticket_id,)
        ).fetchone()
        if ticket is None:
            raise NotFound(
                f"Ticket {ticket_id} does not exist", "search_tickets to find the id"
            )
        if ticket["status"] in ("closed", "merged"):
            raise TicketLocked(
                f"Ticket {ticket_id} is {ticket['status']}",
                "closed or merged tickets cannot be changed",
            )
        after = {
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
        clock = connection.execute(
            "SELECT value FROM world_meta WHERE key = 'task_clock'"
        ).fetchone()["value"]
        connection.execute(
            "INSERT INTO audit (ticket_id, action, before, after, at) "
            "VALUES (?, 'update', ?, ?, ?)",
            (
                ticket_id,
                json.dumps(before, sort_keys=True),
                json.dumps(after, sort_keys=True),
                clock,
            ),
        )
        result: dict[str, object] = dict(
            connection.execute(
                "SELECT * FROM tickets WHERE id = ?", (ticket_id,)
            ).fetchone()
        )
    return result
