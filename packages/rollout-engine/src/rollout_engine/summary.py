"""Count how the attempts of each task and agent ended."""

import json
from collections import Counter
from pathlib import Path
from typing import Any

from rollout_engine.queue import BROKEN_WORLD

GRADED = {"succeeded", "task_failed"}


def summarize(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One entry per task and agent. A broken world is never counted as a failure."""
    replaced = {row["predecessor"] for row in rows}
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in rows:
        key = (row["task"], json.dumps(row["agent"], sort_keys=True))
        groups.setdefault(key, []).append(row)
    summary = []
    for (task, _), attempts in groups.items():
        by_status = Counter(row["status"] for row in attempts)
        summary.append(
            {
                "task": Path(task).name,
                "agent": attempts[0]["agent"],
                "attempts": len(attempts),
                "by_status": dict(by_status),
                "passed": by_status["succeeded"],
                "graded": sum(by_status[status] for status in GRADED),
                "broken_worlds": sum(by_status[status] for status in BROKEN_WORLD),
                "retried": sum(row["id"] in replaced for row in attempts),
            }
        )
    return summary
