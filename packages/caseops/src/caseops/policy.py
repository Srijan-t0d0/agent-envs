"""Support policy: the rules the agent reads and the code enforces."""

from datetime import datetime, timedelta

SLA_HOURS = {"urgent": 4, "high": 24, "normal": 72, "low": 168}
OPEN_STATUSES = frozenset({"open", "pending"})
REFUND_LIMIT_CENTS = 10_000

POLICY_TEXT = f"""\
# Support policy

All times are UTC.

## Escalation
To escalate a ticket, set its priority to urgent and its category to escalation.
Change nothing else on it.

## Response deadlines
A ticket's deadline is its created_at plus the hours for its priority:
urgent {SLA_HOURS["urgent"]}h, high {SLA_HOURS["high"]}h, normal {SLA_HOURS["normal"]}h, \
low {SLA_HOURS["low"]}h.
A ticket is overdue when its status is open or pending and the current time is
later than its deadline. A ticket exactly at its deadline is not yet overdue.
Escalate an overdue ticket.
Do not change closed or merged tickets.

## Triage
billing: charges, invoices, refunds. shipping: delivery, damage, missing items.
technical: errors and outages. account: login, email, profile.
A damaged or missing delivery is high priority.

## Refunds
Refund only against the order the ticket is about.
Total refunds on an order may not exceed what the customer paid.
If a refund request is over ${REFUND_LIMIT_CENTS // 100}, issue no refund at all, not even part of it.
Escalate the ticket instead.

## Duplicates
Merge a duplicate into the customer's oldest open ticket about the same issue.
Only tickets from the same customer can be merged.
"""


def is_overdue(
    status: str, priority: str, created_at: datetime, clock: datetime
) -> bool:
    """True if an open or pending ticket is past its deadline at clock."""
    if priority not in SLA_HOURS:
        raise ValueError(f"unknown priority: {priority!r}")
    if created_at.utcoffset() is None or clock.utcoffset() is None:
        raise ValueError("created_at and clock must be timezone-aware")

    return (status in OPEN_STATUSES) and (
        created_at + timedelta(hours=SLA_HOURS[priority]) < clock
    )
