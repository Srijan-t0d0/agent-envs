"""Load messages into SQLite and search them, in a slow and a fast way each."""

import sqlite3
from collections.abc import Iterable

from shop_corpus.records import Message

INSERT = "INSERT INTO message VALUES (?, ?, ?, ?)"
Row = tuple[str, str, str, str]


def create_tables(db: sqlite3.Connection) -> None:
    db.execute(
        "CREATE TABLE message"
        " (message_id TEXT PRIMARY KEY, customer_id TEXT, sent_on TEXT, text TEXT)"
    )


def to_rows(messages: Iterable[Message]) -> list[Row]:
    return [(m.message_id, m.customer_id, m.sent_on, m.text) for m in messages]


def load_with_commit_per_row(db: sqlite3.Connection, rows: list[Row]) -> None:
    for row in rows:
        with db:
            db.execute(INSERT, row)


def load_in_one_transaction(db: sqlite3.Connection, rows: list[Row]) -> None:
    with db:
        db.executemany(INSERT, rows)


def add_customer_index(db: sqlite3.Connection) -> None:
    db.execute("CREATE INDEX message_by_customer ON message (customer_id, sent_on)")


def add_text_index(db: sqlite3.Connection) -> None:
    db.execute(
        "CREATE VIRTUAL TABLE message_text USING fts5"
        " (text, content='message', content_rowid='rowid')"
    )
    db.execute("INSERT INTO message_text (message_text) VALUES ('rebuild')")
    db.commit()


FIND_BY_CUSTOMER = "SELECT message_id FROM message WHERE customer_id = ? ORDER BY sent_on DESC LIMIT 20"
FIND_TEXT_BY_SCAN = "SELECT message_id FROM message WHERE text LIKE '%' || ? || '%'"
FIND_TEXT_BY_INDEX = (
    "SELECT message_id FROM message WHERE rowid IN"
    " (SELECT rowid FROM message_text WHERE message_text MATCH '\"' || ? || '\"')"
)


def query_plan(db: sqlite3.Connection, query: str, argument: str) -> str:
    steps = db.execute(f"EXPLAIN QUERY PLAN {query}", (argument,))
    return "; ".join(step[3] for step in steps)
