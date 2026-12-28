"""Replace who people are while keeping records that belong together linked.

Ids, names, emails and phones get made-up stand-ins derived from a secret key, so the
same person gets the same stand-in everywhere and nobody without the key can redo
the mapping. Postcode and birth year are blurred, because together they can single
somebody out even without a name.

While the key exists this is pseudonymization: its holder can still link people.
"""

import hashlib
import hmac
import re
from dataclasses import replace

from shop_corpus.records import Corpus, Customer, Message

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE = re.compile(r"\+\d[\d ]{7,}\d")
POSTCODE = re.compile(r"\b\d{3} \d{2}\b")


class Pseudonymizer:
    def __init__(self, key: bytes) -> None:
        if len(key) < 16:
            raise ValueError("key must have at least 16 bytes")
        self._key = key

    def stand_in(self, kind: str, original: str) -> str:
        """The same kind and original always give the same short code."""
        message = f"{kind}\0{original}".encode()
        return hmac.new(self._key, message, hashlib.sha256).hexdigest()[:16]

    def customer(self, customer: Customer) -> Customer:
        code = self.stand_in("customer", customer.customer_id)
        return Customer(
            customer_id=f"C-{code}",
            full_name=f"Person {code}",
            email=f"{code}@anonymous.example",
            phone=f"phone-{code}",
            postcode=blur_postcode(customer.postcode),
            birth_year=blur_birth_year(customer.birth_year),
            household_id=f"H-{self.stand_in('household', customer.household_id)}",
        )

    def order_id(self, order_id: str) -> str:
        return f"ORD-{self.stand_in('order', order_id)}"


def blur_postcode(postcode: str) -> str:
    return f"{postcode[0]}xx xx"


def blur_birth_year(birth_year: str) -> str:
    return f"{birth_year[:3]}0s"


def anonymize_corpus(corpus: Corpus, key: bytes) -> Corpus:
    pseudonymizer = Pseudonymizer(key)
    original_by_id = {customer.customer_id: customer for customer in corpus.customers}
    stand_in_by_id = {
        customer_id: pseudonymizer.customer(customer)
        for customer_id, customer in original_by_id.items()
    }
    return Corpus(
        customers=tuple(stand_in_by_id.values()),
        orders=tuple(
            replace(
                order,
                order_id=pseudonymizer.order_id(order.order_id),
                customer_id=stand_in_by_id[order.customer_id].customer_id,
            )
            for order in corpus.orders
        ),
        messages=tuple(
            _anonymize_message(
                message,
                original_by_id[message.customer_id],
                stand_in_by_id[message.customer_id],
                pseudonymizer,
            )
            for message in corpus.messages
        ),
    )


def _anonymize_message(
    message: Message,
    original: Customer,
    stand_in: Customer,
    pseudonymizer: Pseudonymizer,
) -> Message:
    text = message.text
    # What we know about this customer first: patterns cannot recognise a name.
    known_replacements = {
        original.email: stand_in.email,
        original.phone: stand_in.phone,
        original.full_name: stand_in.full_name,
        original.postcode: stand_in.postcode,
        **{part: "[name]" for part in original.full_name.split()},
    }
    new_order_id = None
    if message.order_id is not None:
        new_order_id = pseudonymizer.order_id(message.order_id)
        known_replacements[message.order_id] = new_order_id
    for identifier, substitute in known_replacements.items():
        text = re.sub(rf"\b{re.escape(identifier)}\b", substitute, text)
        if not identifier[0].isalnum():  # \b does not match before a "+"
            text = text.replace(identifier, substitute)
    # Then anything else that looks like a contact detail, such as somebody else's.
    text = EMAIL.sub(
        lambda found: found[0] if found[0] == stand_in.email else "[email]",
        text,
    )
    text = PHONE.sub("[phone]", text)
    text = POSTCODE.sub("[postcode]", text)
    return replace(
        message,
        message_id=f"M-{pseudonymizer.stand_in('message', message.message_id)}",
        customer_id=stand_in.customer_id,
        order_id=new_order_id,
        text=text,
    )
