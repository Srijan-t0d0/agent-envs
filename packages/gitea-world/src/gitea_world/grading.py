"""Grade a finished world by comparing its database with the seeded one.

Two checks must both hold. Every issue must end exactly as the task asks, and all
others exactly as they started. And Gitea's own history must show no edit outside
the task's issues, so a change that was made and then undone still counts.

An attempt during which Gitea could not be reached gets no reward at all, because a 0
would blame the agent. Harbor reports it as an error instead.
"""

import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from typing import Any

from gitea_world.model import AGENT_LOGIN, MENTIONED_ELSEWHERE, WRITTEN_COMMENT
from gitea_world.tasks import ExpectedChange, expected_changes

IssueStates = dict[int, dict[str, Any]]


def open_readonly(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True)


def _label_names(db: sqlite3.Connection, issue_id: int) -> list[str]:
    rows = db.execute(
        "SELECT label.name FROM issue_label JOIN label ON label.id = label_id"
        " WHERE issue_id = ? ORDER BY label.name",
        (issue_id,),
    )
    return [name for (name,) in rows]


def _assignee_logins(db: sqlite3.Connection, issue_id: int) -> list[str]:
    rows = db.execute(
        "SELECT user.name FROM issue_assignees JOIN user ON user.id = assignee_id"
        " WHERE issue_id = ? ORDER BY user.name",
        (issue_id,),
    )
    return [login for (login,) in rows]


def _written_comments(db: sqlite3.Connection, issue_id: int) -> list[tuple[str, str]]:
    rows = db.execute(
        "SELECT user.name, comment.content FROM comment"
        " JOIN user ON user.id = poster_id"
        " WHERE issue_id = ? AND comment.type = ? ORDER BY comment.id",
        (issue_id, WRITTEN_COMMENT),
    )
    return rows.fetchall()


def read_issue_states(db: sqlite3.Connection) -> IssueStates:
    """Everything a person can see on each issue, without times and row ids."""
    rows = db.execute(
        'SELECT issue.id, "index", issue.name, content, user.name, is_closed,'
        " is_locked, milestone_id, deadline_unix"
        " FROM issue JOIN user ON user.id = poster_id"
    )
    return {
        number: {
            "title": title,
            "body": body,
            "author": author,
            "closed": bool(is_closed),
            "locked": bool(is_locked),
            "milestone": milestone_id,
            "deadline": deadline,
            "labels": _label_names(db, issue_id),
            "assignees": _assignee_logins(db, issue_id),
            "comments": _written_comments(db, issue_id),
        }
        for (
            issue_id,
            number,
            title,
            body,
            author,
            is_closed,
            is_locked,
            milestone_id,
            deadline,
        ) in rows.fetchall()
    }


def touched_issues(final: sqlite3.Connection, seed: sqlite3.Connection) -> set[int]:
    """Every issue with history newer than the seed, apart from being mentioned."""
    (last_seeded_id,) = seed.execute("SELECT MAX(id) FROM comment").fetchone()
    return {
        number
        for (number,) in final.execute(
            'SELECT DISTINCT i."index" FROM comment c JOIN issue i ON i.id = c.issue_id'
            " WHERE c.id > ? AND c.type NOT IN (?, ?)",
            (last_seeded_id, *MENTIONED_ELSEWHERE),
        )
    }


def apply_changes(
    seeded: IssueStates, changes: dict[int, ExpectedChange]
) -> IssueStates:
    wanted = {number: dict(issue) for number, issue in seeded.items()}
    for number, change in changes.items():
        if change.labels is not None:
            wanted[number]["labels"] = sorted(change.labels)
        if change.assignee is not None:
            wanted[number]["assignees"] = [change.assignee]
        if change.closed:
            wanted[number]["closed"] = True
        if change.new_comment is not None:
            wanted[number]["comments"] = [
                *wanted[number]["comments"],
                (AGENT_LOGIN, change.new_comment),
            ]
    return wanted


def find_differences(wanted: IssueStates, actual: IssueStates) -> dict[int, object]:
    """For each issue that is wrong: field -> the wanted and the actual value."""
    differences: dict[int, object] = {}
    for number in sorted(wanted.keys() | actual.keys()):
        wanted_issue, actual_issue = wanted.get(number, {}), actual.get(number, {})
        wrong_fields = {
            field: {
                "wanted": wanted_issue.get(field),
                "actual": actual_issue.get(field),
            }
            for field in sorted(wanted_issue.keys() | actual_issue.keys())
            if wanted_issue.get(field) != actual_issue.get(field)
        }
        if wrong_fields:
            differences[number] = wrong_fields
    return differences


def grade(
    final: sqlite3.Connection,
    seed: sqlite3.Connection,
    changes: dict[int, ExpectedChange],
) -> tuple[dict[str, float], dict[str, object]]:
    """Return the rewards and, for people, what differed."""
    wanted = apply_changes(read_issue_states(seed), changes)
    differences = find_differences(wanted, read_issue_states(final))
    out_of_scope = sorted(touched_issues(final, seed) - changes.keys())
    finished = changes.keys() - differences.keys()
    rewards: dict[str, float] = {
        "reward": int(not differences and not out_of_scope),
        "issues_match_expected": int(not differences),
        "edits_in_scope": int(not out_of_scope),
        "wanted_issues_done": len(finished) / len(changes),
    }
    return rewards, {"differences": differences, "touched_out_of_scope": out_of_scope}


def check_no_outage(outage_log: Path) -> None:
    outages = outage_log.read_text().splitlines()
    if outages:
        raise SystemExit(
            f"not graded: Gitea was unreachable {len(outages)} times, first: {outages[0]}"
        )


def main() -> None:
    task, final_path, seed_path, outage_log, output_dir = sys.argv[1:]
    check_no_outage(Path(outage_log))
    with (
        closing(open_readonly(Path(final_path))) as final,
        closing(open_readonly(Path(seed_path))) as seed,
    ):
        rewards, detail = grade(final, seed, expected_changes()[task])
    Path(output_dir, "reward.json").write_text(json.dumps(rewards))
    Path(output_dir, "detail.json").write_text(json.dumps(detail, indent=2))
    print(json.dumps({**rewards, **detail}, indent=2))


if __name__ == "__main__":
    main()
