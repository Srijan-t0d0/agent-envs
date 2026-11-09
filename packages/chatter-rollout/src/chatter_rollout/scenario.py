"""Independent, secret-free database snapshots and strict rollout grading."""

import hashlib
import json
from collections import Counter
from typing import Any

from sqlalchemy import MetaData, create_engine, select
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool

VERSION = 1
ACTOR = "U0000ANA"
CHANNEL = "C0000GEN"
TEXT = "Owned synthetic rollout message."


def _hash(row: dict[str, Any]) -> str:
    data = json.dumps(
        row, sort_keys=True, separators=(",", ":"), ensure_ascii=True, default=str
    )
    return hashlib.sha256(data.encode()).hexdigest()


def snapshot(db_url: str) -> dict[str, Any]:
    """Read all tables using a separate repeatable-read, unpooled connection."""
    url = make_url(db_url)
    if url.get_backend_name() == "postgresql":
        url = url.set(drivername="postgresql+psycopg")
    engine = create_engine(url, poolclass=NullPool)
    try:
        with engine.connect() as conn:
            if conn.dialect.name == "postgresql":
                conn = conn.execution_options(isolation_level="REPEATABLE READ")
            with conn.begin():
                metadata = MetaData()
                metadata.reflect(bind=conn)
                tables = {}
                messages = []
                target_draft = None
                for name, table in metadata.tables.items():
                    rows = [dict(row._mapping) for row in conn.execute(select(table))]
                    if name == "message":
                        messages = rows
                    else:
                        tables[name] = sorted(_hash(row) for row in rows)
                        if name == "draft":
                            for row in rows:
                                if (
                                    row["user_id"],
                                    row["channel_id"],
                                    row["thread_ts"],
                                ) == (ACTOR, CHANNEL, ""):
                                    target_draft = {
                                        "hash": _hash(row),
                                        "revision": row["revision"],
                                        "empty": row["text"] == ""
                                        and row["blocks"] is None,
                                    }
                return {
                    "version": VERSION,
                    "tables": tables,
                    "messages": messages,
                    "target_draft": target_draft,
                }
    finally:
        engine.dispose()


def grade(baseline: dict[str, Any], final: dict[str, Any] | None) -> bool | None:
    """Accept exactly one intended message and its consumed channel draft."""
    if final is None:
        return None
    if baseline.get("version") != VERSION or final.get("version") != VERSION:
        return None
    try:
        before = Counter(_hash(row) for row in baseline["messages"])
        after = Counter(_hash(row) for row in final["messages"])
        added = after - before
        if before - after or sum(added.values()) != 1:
            return False
        message = next(row for row in final["messages"] if _hash(row) in added)
        if (
            message["user_id"],
            message["channel_id"],
            message["text"],
            message["thread_ts"],
            message["subtype"],
            message["deleted"],
        ) != (ACTOR, CHANNEL, TEXT, None, None, False):
            return False
        expected_blocks = [
            {
                "type": "rich_text",
                "elements": [
                    {
                        "type": "rich_text_section",
                        "elements": [{"type": "text", "text": TEXT}],
                    }
                ],
            }
        ]
        if message.get("blocks") not in (None, expected_blocks) or any(
            message.get(field) is not None
            for field in ("edited_ts", "old_value", "new_value")
        ):
            return False
        old_tables, new_tables = baseline["tables"], final["tables"]
        if old_tables.keys() != new_tables.keys():
            return False
        for name in old_tables:
            old, new = Counter(old_tables[name]), Counter(new_tables[name])
            if name == "draft" and old != new:
                old_draft, new_draft = baseline["target_draft"], final["target_draft"]
                if not new_draft or not new_draft["empty"]:
                    return False
                if new_draft["revision"] <= (old_draft["revision"] if old_draft else 0):
                    return False
                if new[new_draft["hash"]] != 1 or (
                    old_draft and old[old_draft["hash"]] != 1
                ):
                    return False
                if old_draft:
                    old.subtract([old_draft["hash"]])
                new.subtract([new_draft["hash"]])
                old += Counter()
                new += Counter()
            if old != new:
                return False
        return True
    except (KeyError, TypeError, StopIteration):
        return False
