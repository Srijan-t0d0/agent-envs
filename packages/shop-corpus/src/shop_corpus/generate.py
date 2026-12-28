"""Make a linked corpus from a seed. Every person in it is invented."""

import random
from datetime import date, timedelta

from shop_corpus.records import Corpus, Customer, Message, Order

FIRST_NAMES = (
    "Ada", "Bruno", "Chiara", "Dmitri", "Elif", "Farah", "Goran", "Hana",
    "Ivo", "Jonas", "Karin", "Luca", "Mina", "Noor", "Oskar", "Petra",
)  # fmt: skip
LAST_NAMES = (
    "Almeida", "Berger", "Costa", "Dahl", "Eriksen", "Fischer", "Greco", "Horvat",
    "Ito", "Jansen", "Kovac", "Laurent", "Moreau", "Nowak", "Okafor", "Petrov",
)  # fmt: skip
MESSAGE_TEMPLATES = (
    "Hi, this is {name}. Order {order} has not arrived. Call me on {phone}.",
    "Order {order} came with a torn box. Please write to {email}.",
    "I moved. My new postcode is {postcode}. Can order {order} go there?",
    "Why was I charged twice for {order}? {first_name}",
    "The voucher did not work on {order}. My account is {email}.",
    "{first_name} here again, still waiting for an answer about {order}.",
)
FIRST_DAY = date(2025, 1, 1)
ORDER_PERIOD_DAYS = 600


def generate_corpus(household_count: int, seed: int = 11) -> Corpus:
    """Households of one to three people, each with orders and some messages."""
    rng = random.Random(seed)
    customers: list[Customer] = []
    orders: list[Order] = []
    messages: list[Message] = []
    for household_number in range(household_count):
        last_name = rng.choice(LAST_NAMES)
        postcode = f"{rng.randint(100, 999)} {rng.randint(10, 99)}"
        for _ in range(rng.choice((1, 1, 2, 3))):
            customer = _make_customer(
                rng, len(customers), household_number, last_name, postcode
            )
            customers.append(customer)
            for _ in range(rng.randint(1, 4)):
                order = _make_order(rng, len(orders), customer)
                orders.append(order)
                if rng.random() < 0.5:
                    messages.append(_make_message(rng, len(messages), customer, order))
    return Corpus(tuple(customers), tuple(orders), tuple(messages))


def _make_customer(
    rng: random.Random, number: int, household: int, last_name: str, postcode: str
) -> Customer:
    first_name = rng.choice(FIRST_NAMES)
    return Customer(
        customer_id=f"C{number:06}",
        full_name=f"{first_name} {last_name}",
        email=f"{first_name}.{last_name}{number}@mail.example".lower(),
        phone=f"+420 {rng.randint(600, 799)} {rng.randint(100, 999)} {number % 1000:03}",
        postcode=postcode,
        birth_year=str(rng.randint(1945, 2006)),
        household_id=f"H{household:06}",
    )


def _make_order(rng: random.Random, number: int, customer: Customer) -> Order:
    placed_on = FIRST_DAY + timedelta(days=rng.randrange(ORDER_PERIOD_DAYS))
    return Order(
        order_id=f"ORD-{number:07}",
        customer_id=customer.customer_id,
        placed_on=placed_on.isoformat(),
        total_cents=rng.randint(500, 40_000),
    )


def _make_message(
    rng: random.Random, number: int, customer: Customer, order: Order
) -> Message:
    sent_on = date.fromisoformat(order.placed_on) + timedelta(days=rng.randint(1, 30))
    return Message(
        message_id=f"M{number:07}",
        customer_id=customer.customer_id,
        order_id=order.order_id,
        sent_on=sent_on.isoformat(),
        text=rng.choice(MESSAGE_TEMPLATES).format(
            name=customer.full_name,
            first_name=customer.full_name.split()[0],
            email=customer.email,
            phone=customer.phone,
            postcode=customer.postcode,
            order=order.order_id,
        ),
    )
