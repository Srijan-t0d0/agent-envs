"""The generator makes sound data, and the checks notice when data is not."""

from dataclasses import replace

from shop_corpus.generate import generate_corpus
from shop_corpus.quality import find_problems, split_for_household

CORPUS = generate_corpus(60)


def test_same_seed_gives_the_same_corpus() -> None:
    assert generate_corpus(60) == CORPUS
    assert generate_corpus(60, seed=12) != CORPUS


def test_generated_corpus_has_no_problems() -> None:
    assert find_problems(CORPUS) == []


def test_each_kind_of_damage_is_found() -> None:
    message = CORPUS.messages[0]
    other_order = next(
        order for order in CORPUS.orders if order.customer_id != message.customer_id
    )
    damaged_messages = {
        "unknown customer": replace(message, customer_id="C999999"),
        "unknown order": replace(message, order_id="ORD-none"),
        "somebody else": replace(message, order_id=other_order.order_id),
        "sent before": replace(message, sent_on="2000-01-01"),
    }
    for expected, damaged in damaged_messages.items():
        corpus = replace(CORPUS, messages=(damaged, *CORPUS.messages[1:]))
        assert any(expected in problem for problem in find_problems(corpus)), expected


def test_repeated_id_is_found() -> None:
    corpus = replace(CORPUS, orders=(*CORPUS.orders, CORPUS.orders[0]))
    assert find_problems(corpus) == [f"repeated id {CORPUS.orders[0].order_id}"]


def test_split_keeps_about_a_fifth_for_evaluation() -> None:
    sides = [split_for_household(f"H{number:06}") for number in range(2_000)]
    assert 0.17 < sides.count("evaluation") / len(sides) < 0.23
