"""A slow or broken container must not spoil the graph of the others."""

import asyncio
import json
from pathlib import Path
from typing import Any, cast

import pytest

from rollout_engine.evidence import resources
from rollout_engine.world import TaskWorld


def printed(cpu_seconds: int, memory: int = 300) -> bytes:
    lines = [f"usage_usec {cpu_seconds * 1_000_000}", "user_usec 1", str(memory)]
    return "\n".join([*lines, "anon 1", "inactive_file 100", "end", ""]).encode()


class PrintingWorld:
    """The agent's container keeps printing; the database prints once and is slow."""

    async def list_services(self) -> list[str]:
        return ["db", "main"]

    async def stream_inside(self, service: str, *command: str, write: Any) -> int:
        if command[-1].startswith("kill"):
            return 0
        write(b"pid 7\n")
        output = printed(5) if service == "db" else printed(1) + printed(2)
        write(output[:30])  # it arrives in pieces of any size
        write(output[30:])
        if service == "main":
            await asyncio.sleep(0.05)
            write(b"nonsense\nend\n" + printed(3, memory=400))
        await asyncio.sleep(60)
        return 0


def test_a_late_container_keeps_its_last_sample(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(resources, "CHECK_SECONDS", 0.01)
    monkeypatch.setattr(resources, "LONGEST_WAIT_SECONDS", 0.1)
    path = tmp_path / "resources.jsonl"

    async def record() -> None:
        world = cast(TaskWorld, PrintingWorld())
        async with resources.resources_recorded(world, path):
            await asyncio.sleep(0.3)

    asyncio.run(record())
    lines = [json.loads(line)["containers"] for line in path.read_text().splitlines()]
    database = {"cpu_seconds": 5.0, "memory_bytes": 200}
    assert lines == [
        {"db": database, "main": {"cpu_seconds": 2.0, "memory_bytes": 200}},
        {"db": database, "main": {"cpu_seconds": 3.0, "memory_bytes": 300}},
    ]


def test_only_what_left_the_container_counts_as_network() -> None:
    lines = [
        "Inter-|   Receive          |  Transmit",
        " face |bytes    packets errs|bytes    packets",
        "    lo:  900 1 0 0 0 0 0 0  900 1 0 0 0 0 0 0",
        "  eth0:  100 1 0 0 0 0 0 0   20 1 0 0 0 0 0 0",
        "  eth1:123456789 1 0 0 0 0 0 0 5 1 0 0 0 0 0 0",
    ]
    sample = printed(5).decode().replace("end\n", "\n".join(lines))
    assert resources.parse_network(sample) == resources.NetworkCounters(123456889, 25)
    assert resources.parse_sample(sample).cpu_seconds == 5
    assert resources.parse_network(printed(5).decode()) is None
