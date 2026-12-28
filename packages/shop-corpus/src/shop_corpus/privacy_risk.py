"""Measure what anonymizing missed: identifiers left over, and people who stand out."""

import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import astuple

from shop_corpus.records import Corpus, Customer

WORD = re.compile(r"[\w@.+-]+")
LONGEST_IDENTIFIER_WORDS = 4


def _phrases(text: str) -> Iterator[str]:
    """Every run of one to four words: the longest identifier, a phone, has four."""
    words = [word.rstrip(".") for word in WORD.findall(text)]
    for start in range(len(words)):
        for length in range(1, LONGEST_IDENTIFIER_WORDS + 1):
            yield " ".join(words[start : start + length])


def find_leaks(original: Corpus, published: Corpus) -> list[str]:
    """Return every original identifier that still appears as whole words."""
    identifiers = {
        identifier
        for customer in original.customers
        for identifier in (
            customer.customer_id,
            customer.household_id,
            customer.full_name,
            customer.email,
            customer.phone,
        )
    }
    identifiers |= {order.order_id for order in original.orders}
    identifiers |= {message.message_id for message in original.messages}
    return sorted(
        {
            phrase
            for records in (published.customers, published.orders, published.messages)
            for record in records
            for value in astuple(record)
            for phrase in _phrases(str(value))
            if phrase in identifiers
        }
    )


def first_name_leaks(original: Corpus, published: Corpus) -> int:
    """Count messages that still contain their sender's first or last name."""
    names = {c.customer_id: c.full_name.split() for c in original.customers}
    return sum(
        any(name in after.text for name in names[before.customer_id])
        for before, after in zip(original.messages, published.messages, strict=True)
    )


def share_unique(customers: tuple[Customer, ...]) -> float:
    """The share of people nobody else matches on postcode and birth year."""
    group_sizes = Counter((c.postcode, c.birth_year) for c in customers)
    return sum(size == 1 for size in group_sizes.values()) / len(customers)


def share_of_orders_unique(corpus: Corpus) -> float:
    """The share of orders nobody else matches on date and amount."""
    group_sizes = Counter(
        (order.placed_on, order.total_cents) for order in corpus.orders
    )
    return sum(size == 1 for size in group_sizes.values()) / len(corpus.orders)


def smallest_group(customers: tuple[Customer, ...]) -> int:
    """The k in k-anonymity: how many people share the rarest combination."""
    return min(Counter((c.postcode, c.birth_year) for c in customers).values())
