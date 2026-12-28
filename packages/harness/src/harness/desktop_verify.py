"""Grade the files a finished desktop task left behind and write a reward.

desktop_trial saves the workspace once everything on the desktop has stopped; this
only compares it. The reward is 1 when the files are exactly right, else 0. Without
saved files the state is unknown: there is no reward and the exit status is 1, so it
is reported as an error, not a failure.

Run: python -m harness.desktop_verify TASK EVIDENCE_DIR REWARD_FILE
"""

import argparse
import json
import sys
from pathlib import Path

from harness.desktop_files import Tree, grade_tree
from harness.desktop_tasks import FILE_TASKS


def verify_files(evidence: Path, expected: Tree) -> tuple[int | None, str]:
    """Return (reward, reason); reward is None when the state is unknown."""
    final = evidence / "workspace.tar"
    if not final.is_file():
        return None, "no final files: the desktop did not stop cleanly"
    try:
        grade = grade_tree(final.read_bytes(), expected)
    except ValueError as error:
        return 0, f"invalid final files: {error}"
    differences = {key: grade[key] for key in ("missing", "unexpected", "changed")}
    return int(grade["pass"]), f"files={grade['pass']} {json.dumps(differences)}"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", choices=sorted(FILE_TASKS))
    parser.add_argument("evidence", type=Path)
    parser.add_argument("reward", type=Path, help="reward.txt to write")
    args = parser.parse_args()
    reward, reason = verify_files(args.evidence, FILE_TASKS[args.task].expected)
    if reward is None:
        print(f"not graded: {reason}")
        sys.exit(1)
    print(f"{args.task}: {reason}")
    args.reward.write_text(str(reward))


if __name__ == "__main__":
    main()
