"""Anonymized records keep their links and lose the people."""

from dataclasses import replace

import pytest

from shop_corpus.anonymize import anonymize_corpus
from shop_corpus.generate import generate_corpus
from shop_corpus.privacy_risk import (
    find_leaks,
    first_name_leaks,
    share_unique,
    smallest_group,
)
from shop_corpus.quality import find_problems
from shop_corpus.records import Corpus

KEY = b"a test key, not a secret"
ORIGINAL = generate_corpus(300)
PUBLISHED = anonymize_corpus(ORIGINAL, KEY)


def with_first_message(text: str) -> Corpus:
    first, *others = ORIGINAL.messages
    return replace(ORIGINAL, messages=(replace(first, text=text), *others))


def test_links_between_records_survive() -> None:
    assert find_problems(PUBLISHED) == []
    original_owner = [order.customer_id for order in ORIGINAL.orders]
    published_owner = [order.customer_id for order in PUBLISHED.orders]
    assert len(set(zip(original_owner, published_owner, strict=True))) == len(
        set(original_owner)
    )


def test_no_original_identifier_is_left() -> None:
    assert find_leaks(ORIGINAL, PUBLISHED) == []
    assert first_name_leaks(ORIGINAL, PUBLISHED) == 0


def test_leak_check_notices_a_leak() -> None:
    email = ORIGINAL.customers[5].email
    leaky = replace(
        PUBLISHED,
        messages=(
            replace(PUBLISHED.messages[0], text=f"cc {email}"),
            *PUBLISHED.messages[1:],
        ),
    )
    assert find_leaks(ORIGINAL, leaky) == [email]


def test_other_peoples_contact_details_are_removed_too() -> None:
    corpus = with_first_message("Ask my aunt: aunt@home.example, +420 777 123 456.")
    text = anonymize_corpus(corpus, KEY).messages[0].text
    assert text == "Ask my aunt: [email], [phone]."


def test_another_key_gives_other_stand_ins() -> None:
    other = anonymize_corpus(ORIGINAL, b"some other test key")
    assert not {c.customer_id for c in other.customers} & {
        c.customer_id for c in PUBLISHED.customers
    }


def test_short_key_is_refused() -> None:
    with pytest.raises(ValueError, match="16 bytes"):
        anonymize_corpus(ORIGINAL, b"short")


def test_blurring_makes_people_harder_to_single_out() -> None:
    assert share_unique(PUBLISHED.customers) < share_unique(ORIGINAL.customers)
    assert smallest_group(PUBLISHED.customers) >= smallest_group(ORIGINAL.customers)
