"""A cluster that does not answer costs measurements, never attempts."""

import asyncio
import json
from pathlib import Path
from typing import Any

from rollout_engine.cluster_state import (
    ClusterWarning,
    Machine,
    PodCounts,
    read_warning,
)
from rollout_engine.evidence.monitor import Monitor

ATTEMPT_ID = "0123456789abcdef" * 2


def event(count: int) -> dict[str, Any]:
    return {
        "metadata": {"uid": "one", "namespace": f"rollout-{ATTEMPT_ID}"},
        "involvedObject": {"kind": "Pod", "name": "app"},
        "reason": "Unhealthy",
        "message": "x" * 5000,
        "lastTimestamp": "2026-12-29T09:14:06Z",
        "count": count,
    }


class HalfBrokenCluster:
    def __init__(self) -> None:
        self.warning_count = 1

    async def read_machines(self) -> list[Machine]:
        raise ConnectionError

    async def count_pods(self) -> PodCounts:
        return PodCounts(pending=0, running=4)

    async def list_warnings(self) -> list[ClusterWarning]:
        return [read_warning(event(self.warning_count))]


def read_lines(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text().splitlines()]


def test_each_part_fails_alone_and_a_warning_is_saved_once_per_count(
    tmp_path: Path,
) -> None:
    cluster = HalfBrokenCluster()

    async def record() -> None:
        monitor = Monitor(tmp_path, cluster)
        await monitor.record()
        await monitor.record()
        cluster.warning_count = 3
        await monitor.record()

    asyncio.run(record())
    sample = read_lines(tmp_path / "samples.jsonl")[-1]
    assert sample["machines"] is None
    assert sample["pods"] == {"pending": 0, "running": 4}
    assert sample["engine_host"]["cpu_used_cores"] is None  # too soon to say

    warnings = read_lines(tmp_path / "warnings.jsonl")
    assert [warning.pop("count") for warning in warnings] == [1, 3]
    assert warnings[0] == {
        "at": "2026-12-29T09:14:06+00:00",
        "attempt_id": ATTEMPT_ID,
        "object": "pod/app",
        "reason": "Unhealthy",
        "message": "x" * 1024,
    }
