"""Grade one finished attempt from its saved snapshots and write a Harbor reward.

The attempt stops every writer, then saves baseline.json and final-state.json
from independent SQL reads; this only compares them. The reward is 1 when the
scenario's grader accepts the change and the attempt's cleanup completed, else 0.
An unknown state (a snapshot missing, or a grade of None) writes no reward and
exits 1, so Harbor reports a verifier error, not a failing grade.

Run: python -m chatter_rollout.verify --scenario NAME --attempt DIR --reward FILE
"""

import argparse
import json
import sys
from pathlib import Path

from chatter_rollout.scenario import SCENARIOS


def verify(scenario: str, attempt: Path) -> tuple[int | None, str]:
    """Return (reward, reason); reward is None when the state is unknown."""
    receipt = json.loads((attempt / "attempt.json").read_text())
    if receipt.get("scenario") != scenario:
        return None, f"attempt ran {receipt.get('scenario')!r}, not {scenario!r}"
    final_path = attempt / "final-state.json"
    if not final_path.is_file():
        return None, "no final state: writes were not confirmed stopped"
    baseline = json.loads((attempt / "baseline.json").read_text())
    grade = SCENARIOS[scenario].grade(baseline, json.loads(final_path.read_text()))
    if grade is None:
        return None, "grader could not compare these snapshots"
    cleanup = receipt.get("cleanup", {}).get("status")
    reward = int(grade is True and cleanup == "complete")
    return reward, f"grade={grade} cleanup={cleanup}"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", required=True, choices=sorted(SCENARIOS))
    parser.add_argument("--attempt", required=True, type=Path, help="attempt directory")
    parser.add_argument(
        "--reward", required=True, type=Path, help="reward.txt to write"
    )
    args = parser.parse_args()
    reward, reason = verify(args.scenario, args.attempt)
    print(f"{args.scenario}: {reason}")
    if reward is None:
        sys.exit(1)
    args.reward.write_text(str(reward))
    print(f"reward={reward}")


if __name__ == "__main__":
    main()
