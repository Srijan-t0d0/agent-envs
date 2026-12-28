"""Give every row of a stopped Gitea its seeded date; Gitea stamps new rows with now."""

import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timedelta

from gitea_world.model import WRITTEN_COMMENT, Issue, World
from gitea_world.tasks import WORLDS


def to_unix(moment: datetime) -> int:
    return int(moment.timestamp())


def date_issue(db: sqlite3.Connection, number: int, issue: Issue) -> None:
    (issue_id,) = db.execute(
        'SELECT id FROM issue WHERE "index" = ?', (number,)
    ).fetchone()
    opened_at = to_unix(issue.at)
    closed_at = to_unix(issue.closed_at) if issue.closed_at else 0
    db.execute(
        "UPDATE issue SET created_unix = ?, updated_unix = ?, closed_unix = ?"
        " WHERE id = ?",
        (opened_at, to_unix(issue.last_activity), closed_at, issue_id),
    )
    date_comments(db, issue_id, opened_at, issue)


def date_comments(
    db: sqlite3.Connection, issue_id: int, opened_at: int, issue: Issue
) -> None:
    # Label, assignment and close events share this table; they get the opening date.
    db.execute(
        "UPDATE comment SET created_unix = ?, updated_unix = ? WHERE issue_id = ?",
        (opened_at, opened_at, issue_id),
    )
    comment_ids = db.execute(
        "SELECT id FROM comment WHERE issue_id = ? AND type = ? ORDER BY id",
        (issue_id, WRITTEN_COMMENT),
    ).fetchall()
    for (comment_id,), comment in zip(comment_ids, issue.comments, strict=True):
        written_at = to_unix(comment.at)
        db.execute(
            "UPDATE comment SET created_unix = ?, updated_unix = ? WHERE id = ?",
            (written_at, written_at, comment_id),
        )


def set_seeded_dates(db: sqlite3.Connection, world: World) -> None:
    """Replace the real creation times with the seeded ones, in one transaction."""
    day_before_first_issue = to_unix(world.issues[0].at - timedelta(days=1))
    with db:
        for number, issue in enumerate(world.issues, start=1):
            date_issue(db, number, issue)
        for table in ("user", "repository", "label"):
            db.execute(
                f'UPDATE "{table}" SET created_unix = ?, updated_unix = ?',
                (day_before_first_issue, day_before_first_issue),
            )
        # Activity feeds and notifications still carry the real time; nothing needs them.
        db.execute("DELETE FROM action")
        db.execute("DELETE FROM notification")


def main() -> None:
    database, world_name = sys.argv[1:]
    with closing(sqlite3.connect(database)) as db:
        set_seeded_dates(db, WORLDS[world_name])


if __name__ == "__main__":
    main()
