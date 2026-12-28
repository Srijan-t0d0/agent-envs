"""Checks a corpus must pass before anything is built on it, and a safe split."""

import hashlib
from collections import Counter
from collections.abc import Iterable

from shop_corpus.records import Corpus


def find_problems(corpus: Corpus) -> list[str]:
    """Return one line for each broken link, repeated id or impossible date."""
    customer_ids = [customer.customer_id for customer in corpus.customers]
    order_ids = [order.order_id for order in corpus.orders]
    message_ids = [message.message_id for message in corpus.messages]
    problems = [
        f"repeated id {repeated_id}"
        for ids in (customer_ids, order_ids, message_ids)
        for repeated_id in _repeated(ids)
    ]
    known_customers = set(customer_ids)
    order_by_id = {order.order_id: order for order in corpus.orders}
    for order in corpus.orders:
        if order.customer_id not in known_customers:
            problems.append(f"{order.order_id}: unknown customer {order.customer_id}")
    for message in corpus.messages:
        if message.customer_id not in known_customers:
            problems.append(
                f"{message.message_id}: unknown customer {message.customer_id}"
            )
        if message.order_id is None:
            continue
        linked_order = order_by_id.get(message.order_id)
        if linked_order is None:
            problems.append(f"{message.message_id}: unknown order {message.order_id}")
        elif linked_order.customer_id != message.customer_id:
            problems.append(f"{message.message_id}: order belongs to somebody else")
        elif message.sent_on < linked_order.placed_on:
            problems.append(f"{message.message_id}: sent before the order was placed")
    return problems


def _repeated(ids: Iterable[str]) -> list[str]:
    return [value for value, count in Counter(ids).items() if count > 1]


def split_for_household(household_id: str, evaluation_percent: int = 20) -> str:
    """Put a whole household on one side, so nobody's relatives cross the split."""
    digest = hashlib.sha256(household_id.encode()).digest()
    bucket = int.from_bytes(digest[:4]) % 100
    return "evaluation" if bucket < evaluation_percent else "training"
