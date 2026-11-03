"""Generated action sequences preserve the world's five invariants."""

import sqlite3
from contextlib import closing

from hypothesis import example, given
from hypothesis import strategies as st

from caseops.db import open_world
from caseops.domain import issue_refund, merge_tickets, update_ticket
from caseops.errors import DomainError
from caseops.policy import REFUND_LIMIT_CENTS
from caseops.seed import seed_world

RULES = {
    "No order is refunded more than its total_cents": """
        SELECT orders.id
        FROM orders JOIN refunds ON refunds.order_id = orders.id
        GROUP BY orders.id
        HAVING SUM(refunds.amount_cents) > orders.total_cents
    """,
    "No ticket is refunded more than REFUND_LIMIT_CENTS in total": f"""
        SELECT ticket_id FROM refunds
        GROUP BY ticket_id
        HAVING SUM(amount_cents) > {REFUND_LIMIT_CENTS}
    """,
    "No merged ticket points at another merged ticket": """
        SELECT child.id
        FROM tickets AS child JOIN tickets AS parent ON child.merged_into = parent.id
        WHERE parent.status = 'merged'
    """,
    "No merged ticket points at a different customer's ticket": """
        SELECT child.id
        FROM tickets AS child JOIN tickets AS parent ON child.merged_into = parent.id
        WHERE child.customer_id <> parent.customer_id
    """,
    "Refund row count equals refund audit row count": """
        SELECT 1
        WHERE (SELECT COUNT(*) FROM refunds)
           <> (SELECT COUNT(*) FROM audit WHERE action = 'refund')
    """,
}


def check(world: sqlite3.Connection) -> None:
    for name, query in RULES.items():
        rows = world.execute(query).fetchall()
        assert rows == [], name


def fresh_world() -> sqlite3.Connection:
    world = open_world()
    seed_world(world)
    return world


# Tickets 1 and 7 share order 101; ticket 2's order exceeds the per-ticket cap.
amounts = st.integers(min_value=-1, max_value=REFUND_LIMIT_CENTS + 1)
refunds = st.tuples(st.sampled_from([1, 2, 7]), amounts)
# Customer 1's editable tickets make merge chains likely.
merge_ids = st.sampled_from([3, 4, 12])
merges = st.tuples(merge_ids, merge_ids)
# Include the look-alike customer, a closed ticket, and a missing ticket.
ticket_ids = st.sampled_from([1, 2, 3, 4, 5, 6, 7, 12, 999])


@given(st.lists(refunds, max_size=50))
@example([(2, 7500), (2, 7500), (2, 2500)])
@example([(1, 4000), (7, 1000), (7, 999)])
def test_refund_sequences(actions: list[tuple[int, int]]) -> None:
    with closing(fresh_world()) as world:
        check(world)
        for ticket_id, amount in actions:
            try:
                issue_refund(world, ticket_id, amount)
            except DomainError:
                pass  # Rejected actions must preserve the invariants too.
            check(world)


@given(st.lists(merges, max_size=50))
@example([(4, 3), (3, 12), (12, 4)])
def test_merge_sequences(actions: list[tuple[int, int]]) -> None:
    with closing(fresh_world()) as world:
        check(world)
        for duplicate_id, target_id in actions:
            try:
                merge_tickets(world, duplicate_id, target_id)
            except DomainError:
                pass
            check(world)


@given(
    st.lists(
        st.one_of(
            st.tuples(st.just("refund"), ticket_ids, amounts),
            st.tuples(st.just("merge"), ticket_ids, ticket_ids),
            st.tuples(
                st.just("close"),
                ticket_ids,
                st.just("closed"),
            ),
        ),
        max_size=50,
    )
)
@example(
    [("refund", 4, 100), ("merge", 4, 3), ("close", 3, "closed"), ("refund", 4, 1)]
)
def test_mixed_sequences(actions: list[tuple[str, int, int | str]]) -> None:
    with closing(fresh_world()) as world:
        check(world)
        for action, ticket_id, value in actions:
            before = list(world.iterdump())
            audit_count = world.execute("SELECT COUNT(*) FROM audit").fetchone()[0]
            try:
                if action == "refund":
                    assert isinstance(value, int)
                    issue_refund(world, ticket_id, value)
                elif action == "merge":
                    assert isinstance(value, int)
                    merge_tickets(world, ticket_id, value)
                else:
                    assert isinstance(value, str)
                    update_ticket(world, ticket_id, status=value)
            except DomainError:
                assert list(world.iterdump()) == before, "Rejection changed the world"
            else:
                after_count = world.execute("SELECT COUNT(*) FROM audit").fetchone()[0]
                assert after_count > audit_count, "Success did not add an audit row"
            assert not world.in_transaction, "Action left a transaction open"
            check(world)
