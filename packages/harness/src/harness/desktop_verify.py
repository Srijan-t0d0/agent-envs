"""Grade one finished desktop attempt from its saved evidence and write a reward.

The final workspace was read from the frozen desktop into final-file.tar; this only
compares it. The reward is 1 when the files are exactly right and every container
was removed, else 0. An unknown state (writers not confirmed stopped, or no saved
files) writes no reward and exits 1, so it is reported as an error, not a failure.

Run: python -m harness.desktop_verify --task NAME --attempt DIR --reward FILE
"""

import argparse
import json
import sys
from pathlib import Path

from harness.desktop_files import Tree, grade_tree
from harness.desktop_tasks import FILE_TASKS


def verify_files(attempt: Path, expected: Tree) -> tuple[int | None, str]:
    """Return (reward, reason); reward is None when the state is unknown."""
    receipt = json.loads((attempt / "attempt.json").read_text())
    if not (receipt["writers_stopped"] and receipt["final_state_captured"]):
        return None, "no final files: writes were not confirmed stopped"
    if (receipt["cleanup"] or {}).get("removal_verified") is not True:
        return None, "the desktop container was not confirmed removed"
    try:
        grade = grade_tree((attempt / "final-file.tar").read_bytes(), expected)
    except ValueError as error:
        return 0, f"invalid final files: {error}"
    differences = {key: grade[key] for key in ("missing", "unexpected", "changed")}
    return (
        int(grade["pass"]),
        f"files={grade['pass']} {json.dumps(differences)}",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task", required=True, choices=sorted(FILE_TASKS))
    parser.add_argument("--attempt", required=True, type=Path, help="attempt directory")
    parser.add_argument(
        "--reward", required=True, type=Path, help="reward.txt to write"
    )
    args = parser.parse_args()
    reward, reason = verify_files(args.attempt, FILE_TASKS[args.task].expected)
    if reward is None:
        print(f"not graded: {reason}")
        sys.exit(1)
    print(f"{args.task}: {reason}")
    args.reward.write_text(str(reward))
    print(f"reward={reward}")


if __name__ == "__main__":
    main()
