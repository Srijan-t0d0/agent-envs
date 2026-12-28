"""The three kinds of record, how they link, and how they are stored as JSONL."""

import json
from collections.abc import Iterable, Iterator
from dataclasses import asdict, dataclass, fields
from pathlib import Path


@dataclass(frozen=True)
class Customer:
    customer_id: str
    full_name: str
    email: str
    phone: str
    postcode: str
    birth_year: str  # text, because anonymizing turns it into a decade
    household_id: str


@dataclass(frozen=True)
class Order:
    order_id: str
    customer_id: str
    placed_on: str  # ISO date
    total_cents: int


@dataclass(frozen=True)
class Message:
    message_id: str
    customer_id: str
    order_id: str | None
    sent_on: str  # ISO date
    text: str


@dataclass(frozen=True)
class Corpus:
    customers: tuple[Customer, ...]
    orders: tuple[Order, ...]
    messages: tuple[Message, ...]


def write_corpus(corpus: Corpus, folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for field in fields(corpus):
        with (folder / f"{field.name}.jsonl").open("w", encoding="utf-8") as output:
            for record in getattr(corpus, field.name):
                output.write(json.dumps(asdict(record), ensure_ascii=False) + "\n")


def stream_records[Record](path: Path, record_type: type[Record]) -> Iterator[Record]:
    """Yield one record at a time, so a large file never has to fit in memory."""
    with path.open(encoding="utf-8") as lines:
        for line in lines:
            yield record_type(**json.loads(line))


def read_corpus(folder: Path) -> Corpus:
    def load[Record](name: str, record_type: type[Record]) -> Iterable[Record]:
        return stream_records(folder / f"{name}.jsonl", record_type)

    return Corpus(
        tuple(load("customers", Customer)),
        tuple(load("orders", Order)),
        tuple(load("messages", Message)),
    )
