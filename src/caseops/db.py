"""Open a CaseOps world database with the schema applied."""

import sqlite3
from pathlib import Path

SCHEMA = Path(__file__).with_name("schema.sql")


def open_world(path: str = ":memory:") -> sqlite3.Connection:
    """Connect, turn on foreign keys, return rows by column name, apply SCHEMA."""
    raise NotImplementedError
