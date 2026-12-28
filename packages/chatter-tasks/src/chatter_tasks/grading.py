"""Grade a finished trial from the two saved states of its world.

The reward is 1 when the scenario's grader accepts the change, else 0. When the final
state is unknown there is no reward, and Harbor reports an error, not a failed agent.

Run: python -m chatter_tasks.grading SCENARIO EVIDENCE_DIR REWARD_FILE
"""

import argparse
import json
import sys
from pathlib import Path

from chatter_tasks.scenario import SCENARIOS


def grade_trial(scenario: str, evidence: Path) -> tuple[int | None, str]:
    """Return (reward, reason); reward is None when the state is unknown."""
    crashed = evidence / "crashed.json"
    if crashed.is_file():
        return None, f"{json.loads(crashed.read_text())} crashed during the trial"
    final = evidence / "final-state.json"
    if not final.is_file():
        return None, "no final state: the app did not stop cleanly"
    baseline = json.loads((evidence / "baseline.json").read_text())
    grade = SCENARIOS[scenario].grade(baseline, json.loads(final.read_text()))
    if grade is None:
        return None, "the saved states cannot be compared"
    return int(grade), f"grade={grade}"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", choices=sorted(SCENARIOS))
    parser.add_argument("evidence", type=Path)
    parser.add_argument("reward", type=Path)
    args = parser.parse_args()
    reward, reason = grade_trial(args.scenario, args.evidence)
    if reward is None:
        print(f"not graded: {reason}")
        sys.exit(1)
    print(f"{args.scenario}: {reason}")
    args.reward.write_text(str(reward))


if __name__ == "__main__":
    main()
