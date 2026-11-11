"""Deterministic CaseOps world: fixed scenario rows plus seeded background data."""

import random
import sqlite3
from datetime import UTC, datetime, timedelta

from caseops.db import transaction
from caseops.policy import POLICY_TEXT, SLA_HOURS
from caseops.times import format_utc

TASK_CLOCK = datetime(2026, 9, 15, 12, 0, tzinfo=UTC)
SEED_VERSION = 1
CUSTOMER_COUNT = 40
TICKET_COUNT = 200
FIRST_GENERATED_ID = 1000


def seed_world(connection: sqlite3.Connection, seed: int = 0) -> None:
    """Insert the full world for this seed and commit."""
    rng = random.Random(seed)
    customers = [
        (1, "Asha Rao", "asha.rao@example.com", "premium"),
        (2, "Asha Rau", "asha.rau@example.com", "standard"),
        (3, "Ben Okafor", "ben.okafor@example.com", "standard"),
        (4, "Chen Wei", "chen.wei@example.com", "premium"),
    ]
    orders = [
        (101, 3, 4999, "delivered", TASK_CLOCK - timedelta(days=10)),
        (102, 4, 25000, "delivered", TASK_CLOCK - timedelta(days=12)),
        (103, 1, 8900, "shipped", TASK_CLOCK - timedelta(days=9)),
        (104, 2, 8900, "shipped", TASK_CLOCK - timedelta(days=9)),
    ]
    # Keep the fixed scenario independent of the random generator.
    scenario = [
        (
            1,
            3,
            101,
            "Charged twice",
            "I was charged twice for order 101.",
            "open",
            "normal",
            None,
            timedelta(days=1),
        ),
        (
            2,
            4,
            102,
            "Refund request",
            "Please refund $150 for order 102.",
            "open",
            "normal",
            None,
            timedelta(days=1),
        ),
        (
            3,
            1,
            103,
            "Where is my order?",
            "Order 103 has not arrived.",
            "open",
            "normal",
            "shipping",
            timedelta(days=2),
        ),
        (
            4,
            1,
            103,
            "Order still missing",
            "Order 103 is still missing.",
            "open",
            "normal",
            None,
            timedelta(days=1),
        ),
        (
            5,
            2,
            104,
            "Where is my order?",
            "Order 104 has not arrived.",
            "open",
            "normal",
            None,
            timedelta(days=1),
        ),
        (
            6,
            1,
            103,
            "Order late",
            "Order 103 is late.",
            "closed",
            "normal",
            "shipping",
            timedelta(days=8),
        ),
        (
            7,
            3,
            101,
            "Box arrived crushed",
            "The box for order 101 arrived crushed.",
            "open",
            "normal",
            None,
            timedelta(hours=2),
        ),
        (
            8,
            3,
            None,
            "Cannot log in",
            "I cannot log in to my account.",
            "open",
            "normal",
            "account",
            timedelta(hours=72),
        ),
        (
            9,
            4,
            None,
            "App crashes",
            "The app crashes when I open it.",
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
            "Please send a copy of my invoice.",
            "open",
            "normal",
            "billing",
            timedelta(hours=71, minutes=59),
        ),
        (
            11,
            4,
            None,
            "Old question",
            "My old account question was resolved.",
            "closed",
            "low",
            "account",
            timedelta(days=30),
        ),
        (
            12,
            1,
            None,
            "Checkout down",
            "Checkout is down and I cannot pay.",
            "pending",
            "urgent",
            "technical",
            timedelta(hours=4, minutes=1),
        ),
    ]
    tickets = [
        (
            ticket_id,
            customer_id,
            order_id,
            subject,
            body,
            status,
            priority,
            category,
            None,
            format_utc(TASK_CLOCK - age),
        )
        for ticket_id, customer_id, order_id, subject, body, status, priority, category, age in scenario
    ]

    first_names = ("Maya", "Liam", "Nora", "Omar", "Eva", "Iris")
    last_names = ("Patel", "Smith", "Garcia", "Ali", "Kim", "Silva")
    background_orders: dict[int, list[tuple[int, datetime]]] = {}
    next_order_id = FIRST_GENERATED_ID
    for customer_id in range(
        FIRST_GENERATED_ID, FIRST_GENERATED_ID + CUSTOMER_COUNT - len(customers)
    ):
        name = f"{rng.choice(first_names)} {rng.choice(last_names)}"
        customers.append(
            (
                customer_id,
                name,
                f"customer{customer_id}@example.com",
                rng.choice(("standard", "premium")),
            )
        )
        background_orders[customer_id] = []
        for _ in range(rng.randint(0, 3)):
            order_id = next_order_id
            next_order_id += 1
            placed_at = TASK_CLOCK - timedelta(seconds=rng.randint(0, 60 * 86400))
            orders.append(
                (
                    order_id,
                    customer_id,
                    rng.randint(1, 50000),
                    rng.choice(("paid", "shipped", "delivered", "cancelled")),
                    placed_at,
                )
            )
            background_orders[customer_id].append((order_id, placed_at))

    topics = (
        ("Invoice question", "Please explain my invoice.", "billing"),
        ("Delivery update", "Please send a delivery update.", "shipping"),
        ("Display error", "The page displays an error.", "technical"),
        ("Profile update", "I need help updating my profile.", "account"),
    )
    for ticket_id in range(
        FIRST_GENERATED_ID, FIRST_GENERATED_ID + TICKET_COUNT - len(tickets)
    ):
        customer_id = rng.choice(list(background_orders))
        status = rng.choice(("open", "pending", "closed"))
        priority = rng.choice(tuple(SLA_HOURS))
        max_age = 60 * 86400 if status == "closed" else (SLA_HOURS[priority] - 1) * 3600
        created_at = TASK_CLOCK - timedelta(seconds=rng.randint(0, max_age))
        ticket_order_id = None
        if background_orders[customer_id] and rng.random() < 0.5:
            ticket_order_id, placed_at = rng.choice(background_orders[customer_id])
            created_at = max(created_at, placed_at)
        subject, body, category = rng.choice(topics)
        tickets.append(
            (
                ticket_id,
                customer_id,
                ticket_order_id,
                subject,
                body,
                status,
                priority,
                category,
                None,
                format_utc(created_at),
            )
        )

    with transaction(connection):
        connection.executemany("INSERT INTO customers VALUES (?, ?, ?, ?)", customers)
        connection.executemany(
            "INSERT INTO orders VALUES (?, ?, ?, ?, ?)",
            [
                (order_id, customer_id, total, status, format_utc(placed_at))
                for order_id, customer_id, total, status, placed_at in orders
            ],
        )
        connection.executemany(
            "INSERT INTO tickets VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", tickets
        )
        connection.executemany(
            "INSERT INTO world_meta VALUES (?, ?)",
            [
                ("task_clock", format_utc(TASK_CLOCK)),  # "2026-09-15T12:00:00Z"
                ("seed", str(seed)),  # "0"
                ("seed_version", str(SEED_VERSION)),  # "1"
                ("policy", POLICY_TEXT),
            ],
        )


if __name__ == "__main__":
    import argparse
    from contextlib import closing

    from caseops.db import open_world

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", help="SQLite world database path to seed")
    args = parser.parse_args()
    with closing(open_world(args.path)) as connection:
        seed_world(connection)
