"""Open a CaseOps world database with the schema applied."""

import sqlite3
from pathlib import Path

SCHEMA = Path(__file__).with_name("schema.sql")


def open_world(path: str = ":memory:") -> sqlite3.Connection:
    """Connect, turn on foreign keys, return rows by column name, apply SCHEMA."""
    connection = sqlite3.connect(path)
    connection.execute("PRAGMA foreign_keys = ON")
    connection.row_factory = sqlite3.Row
    connection.executescript(SCHEMA.read_text(encoding="utf-8"))
    return connection
