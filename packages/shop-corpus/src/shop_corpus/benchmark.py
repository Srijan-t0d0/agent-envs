"""Time loading and searching, and print the results as a Markdown table."""

import sqlite3
import statistics
import tempfile
import time
from collections.abc import Callable
from contextlib import closing
from pathlib import Path

from shop_corpus import storage
from shop_corpus.records import Corpus

REPEATS = 30
ROWS_FOR_SLOW_LOAD = 2_000


def milliseconds(action: Callable[[], object]) -> float:
    started = time.perf_counter()
    action()
    return (time.perf_counter() - started) * 1000


def measure_load(
    folder: Path,
    rows: list[storage.Row],
    load: Callable[[sqlite3.Connection, list[storage.Row]], None],
) -> float:
    """Rows per second into a new database file."""
    with closing(sqlite3.connect(folder / f"{load.__name__}.db")) as db:
        storage.create_tables(db)
        return len(rows) / (milliseconds(lambda: load(db, rows)) / 1000)


def describe_query(
    db: sqlite3.Connection, name: str, query: str, arguments: list[str]
) -> str:
    timings = [
        milliseconds(lambda: db.execute(query, (argument,)).fetchall())  # noqa: B023
        for argument in arguments
    ]
    p95 = statistics.quantiles(timings, n=20)[18]
    plan = storage.query_plan(db, query, arguments[0])
    return f"| {name} | {statistics.median(timings):.3f} | {p95:.3f} | {plan} |"


def run_benchmark(corpus: Corpus) -> str:
    rows = storage.to_rows(corpus.messages)
    step = max(1, len(rows) // REPEATS)
    sampled_messages = corpus.messages[::step][:REPEATS]
    customer_ids = [message.customer_id for message in sampled_messages]
    order_ids = [message.order_id or "" for message in sampled_messages]
    with tempfile.TemporaryDirectory() as directory:
        folder = Path(directory)
        slow = measure_load(
            folder, rows[:ROWS_FOR_SLOW_LOAD], storage.load_with_commit_per_row
        )
        fast = measure_load(folder, rows, storage.load_in_one_transaction)
        with closing(
            sqlite3.connect(folder / f"{storage.load_in_one_transaction.__name__}.db")
        ) as db:
            queries = [
                describe_query(
                    db, "customer, no index", storage.FIND_BY_CUSTOMER, customer_ids
                ),
                describe_query(
                    db, "text, full scan", storage.FIND_TEXT_BY_SCAN, order_ids
                ),
            ]
            customer_index_ms = milliseconds(lambda: storage.add_customer_index(db))
            text_index_ms = milliseconds(lambda: storage.add_text_index(db))
            queries += [
                describe_query(
                    db, "customer, index", storage.FIND_BY_CUSTOMER, customer_ids
                ),
                describe_query(
                    db, "text, full-text index", storage.FIND_TEXT_BY_INDEX, order_ids
                ),
            ]
    index_note = (
        f"Building the indexes took {customer_index_ms:.0f} ms (customer) and"
        f" {text_index_ms:.0f} ms (text)."
    )
    return "\n".join(
        [
            f"{len(rows):,} messages, {REPEATS} different lookups per query.",
            "",
            "| Load | Rows per second |",
            "| --- | --- |",
            f"| commit per row (first {ROWS_FOR_SLOW_LOAD:,} rows) | {slow:,.0f} |",
            f"| one transaction | {fast:,.0f} |",
            "",
            index_note,
            "",
            "| Query | Median ms | p95 ms | Plan |",
            "| --- | --- | --- | --- |",
            *queries,
        ]
    )
