"""Our own rules for turning recorded samples and steps into totals."""

import json
from pathlib import Path
from typing import Any

import pytest

from dashboard.network_use import measure_network
from dashboard.resources import read_resource_usage
from dashboard.trajectory import read_trajectory


def write_lines(path: Path, lines: list[dict[str, Any]]) -> Path:
    path.write_text("".join(json.dumps(line) + "\n" for line in lines))
    return path


def make_sample(second: int, **containers: tuple[float, int]) -> dict[str, Any]:
    return {
        "at": f"2026-01-01T00:00:{second:02}+00:00",
        "containers": {
            name: {"cpu_seconds": cpu, "memory_bytes": memory}
            for name, (cpu, memory) in containers.items()
        },
    }


def test_resource_usage_adds_containers_that_come_and_go(tmp_path: Path) -> None:
    samples = [
        make_sample(0, app=(1.0, 100)),
        make_sample(2, app=(2.0, 300), tools=(3.0, 50)),
        make_sample(4, tools=(3.5, 60)),  # the app has stopped
    ]
    usage = read_resource_usage(write_lines(tmp_path / "resources.jsonl", samples), [])
    assert usage is not None
    assert [sample.cpu_cores for sample in usage.samples] == [0, 2.0, 0.25]
    assert usage.peak_memory_bytes == 350  # together, not each one's own peak
    assert usage.cpu_seconds == 5.5
    assert [container.name for container in usage.containers] == ["app", "tools"]


def test_usage_is_shared_out_over_steps(tmp_path: Path) -> None:
    samples = [
        make_sample(0, app=(0.0, 100)),
        make_sample(2, app=(2.0, 300)),  # one core busy
        make_sample(4, app=(2.0, 200)),  # idle
    ]
    turns: list[dict[str, Any]] = [
        {"started_at": "2026-01-01T00:00:01+00:00", "duration_seconds": 2.0},
        {"started_at": "2026-01-01T00:00:03+00:00", "duration_seconds": 0.8},
        {"duration_seconds": 1.0},  # no start time, so it cannot be placed
    ]
    path = write_lines(
        tmp_path / "episode.jsonl", [turn | {"reply": {}} for turn in turns]
    )
    steps = read_trajectory(path, lambda _: None).steps
    usage = read_resource_usage(
        write_lines(tmp_path / "resources.jsonl", samples), steps
    )
    assert usage is not None
    assert [
        (step.step, step.cpu_seconds, step.peak_memory_bytes) for step in usage.steps
    ] == [(1, 1.0, 300), (2, 0.0, 200)]


def test_missing_samples_are_not_zero_usage(tmp_path: Path) -> None:
    assert read_resource_usage(tmp_path / "resources.jsonl", []) is None


@pytest.mark.parametrize(
    ("timing", "step_seconds", "call_seconds"),
    [
        # each call is timed; they overlap, so the step takes less than their sum
        ({"execution_seconds": 2.0, "tool_seconds": [1.5, 2.0]}, 2.0, [1.5, 2.0]),
        # the desktop agent: whatever the model did not take
        ({"duration_seconds": 5.0, "provider_seconds": 4.0}, 1.0, [None, None]),
        ({}, None, [None, None]),
    ],
)
def test_tool_time(
    tmp_path: Path,
    timing: dict[str, Any],
    step_seconds: float | None,
    call_seconds: list[float | None],
) -> None:
    calls = [{"function": {"name": name, "arguments": "{}"}} for name in ("a", "b")]
    turn = {"reply": {"tool_calls": calls}, "results": ["", ""]} | timing
    path = write_lines(tmp_path / "episode.jsonl", [turn])
    [step] = read_trajectory(path, lambda _: None).steps
    assert step.tool_seconds == step_seconds
    assert [call.seconds for call in step.tool_calls] == call_seconds


def test_network_counters_that_restart_still_add_up() -> None:
    counts: list[int | None] = [100, 300, None, 50, 90]  # the pod restarted
    lines = [
        {
            "at": f"2026-01-01T00:00:{2 * index:02}+00:00",
            "network": {"app": {"received_bytes": count}},
        }
        for index, count in enumerate(counts)
    ]
    use = measure_network(lines)
    assert use is not None
    (app,) = use.services
    assert app.received_bytes == 390
    assert app.received_bytes_per_second == [None, 100, None, 25, 20]
    assert app.sent_bytes is None  # never measured, so not zero
