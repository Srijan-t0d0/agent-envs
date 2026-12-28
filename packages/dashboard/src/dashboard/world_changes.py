"""Finds what a run changed, from the world saved before and after it.

Chatter attempts save baseline.json and final-state.json. Every table is there as one
fingerprint per row; messages and a few tables also have their contents.
"""

from collections import Counter
from pathlib import Path
from typing import Any

from dashboard.files import read_json_object
from dashboard.json_values import nested_value, shorten_texts
from dashboard.models import WorldChange

MESSAGE_TABLE = "message"
DRAFT_TABLE = "draft"
MESSAGE_KEY = ("channel_id", "ts")
# Looking around changes these, so how often says nothing about a run.
READ_STATE_TABLES = {"activity_mark", "read_marker"}
TABLE_MEANINGS = {"saved_item": "a message saved for later or as a to-do"}
Row = dict[str, Any]


def read_world_changes(attempt_folder: Path) -> list[WorldChange] | None:
    """None when this attempt did not save its world."""
    start = read_json_object(attempt_folder / "baseline.json")
    end = read_json_object(attempt_folder / "final-state.json")
    if start is None or end is None:
        return None
    return (
        _message_changes(start, end)
        + _draft_changes(start, end)
        + _table_changes(start, end)
    )


def _message_changes(start: Row, end: Row) -> list[WorldChange]:
    def by_key(world: Row) -> dict[tuple[Any, ...], Row]:
        return {
            tuple(row.get(column) for column in MESSAGE_KEY): row
            for row in _rows(world.get("messages"))
        }

    before, after = by_key(start), by_key(end)
    return [
        _describe_change(MESSAGE_TABLE, before.get(key), after.get(key))
        for key in dict.fromkeys([*before, *after])
        if before.get(key) != after.get(key)
    ]


def _draft_changes(start: Row, end: Row) -> list[WorldChange]:
    """Drafts are saved apart from the tables, by channel and thread."""

    def by_place(world: Row) -> dict[str, Row]:
        drafts = world.get("drafts")
        if not isinstance(drafts, dict):
            return {}
        return {
            place: {
                "channel_id": channel_id,
                "thread_ts": thread_ts or None,
                **dict(sorted(draft.items(), reverse=True)),  # the hash comes last
            }
            for place, draft in drafts.items()
            if isinstance(draft, dict)
            for channel_id, _, thread_ts in [place.partition("|")]
        }

    before, after = by_place(start), by_place(end)
    return [
        _describe_change(DRAFT_TABLE, before.get(place), after.get(place))
        for place in dict.fromkeys([*before, *after])
        if before.get(place) != after.get(place)
    ]


def _table_changes(start: Row, end: Row) -> list[WorldChange]:
    start_tables, end_tables = start.get("tables"), end.get("tables")
    if not isinstance(start_tables, dict) or not isinstance(end_tables, dict):
        return []
    changes: list[WorldChange] = []
    for table in sorted(start_tables.keys() | end_tables.keys()):
        fingerprints_before = Counter(_texts(start_tables.get(table)))
        fingerprints_after = Counter(_texts(end_tables.get(table)))
        is_already_listed = table == DRAFT_TABLE and "drafts" in end
        if is_already_listed or fingerprints_before == fingerprints_after:
            continue
        rows_before = _rows(nested_value(start, "rows", table))
        rows_after = _rows(nested_value(end, "rows", table))
        removed = [row for row in rows_before if row not in rows_after]
        added = [row for row in rows_after if row not in rows_before]
        if removed or added:
            changes += [_describe_change(table, row, None) for row in removed]
            changes += [_describe_change(table, None, row) for row in added]
        else:
            removed_count = (fingerprints_before - fingerprints_after).total()
            added_count = (fingerprints_after - fingerprints_before).total()
            changes += [_change_without_contents(table, "removed")] * removed_count
            changes += [_change_without_contents(table, "added")] * added_count
    return changes


def _describe_change(table: str, before: Row | None, after: Row | None) -> WorldChange:
    changed_columns = None
    if before is not None and after is not None:
        changed_columns = {
            column
            for column in before.keys() | after.keys()
            if before.get(column) != after.get(column)
        }
    return WorldChange(
        table=table,
        kind="added" if before is None else "removed" if after is None else "changed",
        before=_columns(before, changed_columns),
        after=_columns(after, changed_columns),
        has_contents=True,
        seen_in_passing_runs=None,
    )


def _change_without_contents(table: str, kind: Any) -> WorldChange:
    return WorldChange(
        table=table,
        kind=kind,
        before={},
        after={},
        has_contents=False,
        seen_in_passing_runs=None,
    )


def _columns(row: Row | None, only: set[str] | None) -> Row:
    """The row's columns that hold something, or just the changed ones."""
    return {
        column: shorten_texts(value)
        for column, value in (row or {}).items()
        if (value not in (None, False) if only is None else column in only)
    }


def mark_seen_in_passing_runs(
    changes: list[WorldChange], passing_runs: list[list[WorldChange]]
) -> list[WorldChange]:
    """Mark changes to tables that a passing run of the same task also changed.

    The others stand out: no run that passed ever touched those tables.
    """
    if not passing_runs:
        return changes
    usual_tables = {change.table for run in passing_runs for change in run}
    return [
        change.model_copy(update={"seen_in_passing_runs": change.table in usual_tables})
        for change in changes
    ]


def describe_unusual_changes(
    changes: list[WorldChange], passing_runs: list[list[WorldChange]]
) -> list[str]:
    """Tables where this run added more or fewer rows than any passing run did."""
    if not passing_runs:
        return []
    added_here = _count_added_rows(changes)
    added_in_passing_runs = [_count_added_rows(run) for run in passing_runs]
    descriptions = []
    for table in sorted(added_here.keys() | set().union(*added_in_passing_runs)):
        usual_counts = [counts[table] for counts in added_in_passing_runs]
        fewest, most = min(usual_counts), max(usual_counts)
        if table in READ_STATE_TABLES or fewest <= added_here[table] <= most:
            continue
        name = (
            f"{table} ({TABLE_MEANINGS[table]})" if table in TABLE_MEANINGS else table
        )
        usual = f"{fewest}" if fewest == most else f"{fewest} to {most}"
        descriptions.append(f"{name}: {added_here[table]} added, passing runs {usual}")
    return descriptions


def _count_added_rows(changes: list[WorldChange]) -> Counter[str]:
    return Counter(change.table for change in changes if change.kind == "added")


def _rows(value: Any) -> list[Row]:
    if not isinstance(value, list):
        return []
    return [row for row in value if isinstance(row, dict)]


def _texts(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [text for text in value if isinstance(text, str)]
