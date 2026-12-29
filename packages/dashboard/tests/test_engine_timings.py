"""Our own rules for where an engine attempt's time went."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from test_engine import FakeQueue, make_status_row

from dashboard.attempt_store import AttemptStore
from dashboard.engine_job_models import EngineJobReport, PodPhase
from dashboard.engine_models import AttemptStage, AttemptTimeline, PodStart
from dashboard.pod_report import split_into_phases

JOB_ID = "f" * 32
START = datetime(2026, 12, 1, 10, tzinfo=UTC)


def moment(second: float) -> str:
    return (START + timedelta(seconds=second)).isoformat()


def write_lines(path: Path, lines: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(line) + "\n" for line in lines))


def make_attempt(
    root: Path, ident: str, *, claimed: float, install_seconds: float | None
) -> dict[str, Any]:
    """It works from second 10 to 14 after it was claimed, and ends at 20."""
    folder = root / "artifacts" / ident
    events = [("agent-start", 2), ("agent-end", 15)]
    write_lines(
        folder / "progress.jsonl",
        [{"event": event, "at": moment(claimed + at)} for event, at in events],
    )
    turn = {"reply": {}, "provider_seconds": 4.0, "duration_seconds": 4.0}
    write_lines(
        folder / "agent" / "episode.jsonl",
        [turn | {"started_at": moment(claimed + 10)}],
    )
    if install_seconds is not None:
        steps = [("install-harness", 3, install_seconds), ("delete-world", 17, 2)]
        write_lines(
            folder / "steps.jsonl",
            [
                {"name": name, "started_at": moment(claimed + at), "seconds": seconds}
                for name, at, seconds in steps
            ],
        )
    return make_status_row(
        id=ident,
        status="succeeded",
        agent={"kind": "tools"},
        created_at=moment(0),
        claimed_at=moment(claimed),
        finished_at=moment(claimed + 20),
    )


def read_timeline(root: Path, row: dict[str, Any]) -> AttemptTimeline:
    return AttemptStore(root, FakeQueue(row)).read_performance(row["id"]).timeline


def read_job(root: Path, *rows: dict[str, Any]) -> EngineJobReport:
    return AttemptStore(root, FakeQueue(*rows)).read_job(JOB_ID)


def test_time_that_no_step_covers_is_shown(tmp_path: Path) -> None:
    row = make_attempt(tmp_path, "a" * 32, claimed=5, install_seconds=6)
    stages = {stage.name: stage for stage in read_timeline(tmp_path, row).stages}
    prepare = stages[AttemptStage.PREPARE_AGENT]
    assert prepare.seconds == 8  # from the agent's start to its first turn
    gaps = [(gap.start_seconds, gap.seconds) for gap in prepare.unmeasured]
    assert gaps == [(2, 1), (9, 1)]
    assert prepare.unmeasured_seconds == 2
    assert stages[AttemptStage.AGENT_WORKS].unmeasured_seconds == 0
    assert stages[AttemptStage.GRADE].unmeasured_seconds == 3  # nothing recorded
    assert sum(stage.seconds or 0 for stage in stages.values()) == 25
    longest = [
        step.name
        for stage in stages.values()
        for step in stage.steps
        if step.is_longest
    ]
    assert longest == ["Install the harness"]


def test_a_running_attempt_shows_what_has_ended(tmp_path: Path) -> None:
    row = make_attempt(tmp_path, "a" * 32, claimed=5, install_seconds=6)
    folder = tmp_path / "artifacts" / row["id"]
    (folder / "agent" / "episode.jsonl").unlink()
    write_lines(folder / "progress.jsonl", [{"event": "agent-start", "at": moment(7)}])
    steps = (folder / "steps.jsonl").read_text().splitlines()
    (folder / "steps.jsonl").write_text(steps[0] + "\n")
    running = row | {"status": "running", "finished_at": None, "result": None}
    *_, latest = read_timeline(tmp_path, running).stages
    assert (latest.name, latest.seconds) == (AttemptStage.PREPARE_AGENT, None)
    assert [step.name for step in latest.steps] == ["Install the harness"]


def test_a_job_counts_what_it_knows(tmp_path: Path) -> None:
    first = make_attempt(tmp_path, "a" * 32, claimed=0, install_seconds=4)
    second = make_attempt(tmp_path, "b" * 32, claimed=10, install_seconds=6)
    older = make_attempt(tmp_path, "c" * 32, claimed=30, install_seconds=None)
    broken = make_status_row(
        id="d" * 32,
        status="setup_error",
        agent={"kind": "tools"},
        created_at=moment(0),
        claimed_at=moment(50),
        finished_at=moment(70),
    )
    report = read_job(tmp_path, first, second, older, broken)
    assert report.working_share == pytest.approx(12 / 80)  # a broken world works 0 s
    assert (report.graded, len(report.problems)) == (3, 1)
    assert report.graded_per_hour == pytest.approx(3 / (70 / 3600))
    assert report.most_running == 2
    (install,) = (step for step in report.steps if step.name == "Install the harness")
    assert (install.attempts, install.median_seconds) == (2, 5)
    assert (install.slow_seconds, install.is_percentile) == (6, False)


def make_sample(second: float, machines: int) -> dict[str, Any]:
    reading = {"type": "m7g.xlarge", "cpu_used_cores": 1.0, "cpu_total_cores": 4.0}
    return {
        "at": moment(second),
        "machines": [reading | {"name": f"machine-{n}"} for n in range(machines)],
        "pods": None,
        "engine_host": None,
    }


def test_cost_covers_only_the_measured_time_of_the_job(tmp_path: Path) -> None:
    first = make_attempt(tmp_path, "a" * 32, claimed=0, install_seconds=4)
    second = make_attempt(tmp_path, "b" * 32, claimed=100, install_seconds=6)
    monitor = tmp_path / "monitor"
    # One before the job, 20 measured seconds, a long silence, 10 measured seconds.
    moments = [(-5, 9), (0, 2), (10, 2), (20, 2), (100, 3), (110, 3), (125, 9)]
    write_lines(monitor / "samples.jsonl", [make_sample(*each) for each in moments])
    assert read_job(tmp_path, first, second).cost is None  # no prices
    prices = {"machine_usd_per_hour": 3.6, "cluster_usd_per_hour": 36.0}
    write_lines(monitor / "prices.json", [prices])

    cost = read_job(tmp_path, first, second).cost
    assert cost is not None
    assert (cost.measured_seconds, cost.is_shared) == (30, False)
    assert cost.estimated_usd == pytest.approx((20 * 2 + 10 * 3) * 0.001 + 30 * 0.01)
    assert cost.usd_per_graded_attempt == pytest.approx(cost.estimated_usd / 2)

    other_job = second | {"id": "c" * 32, "job_id": "e" * 32}
    shared = read_job(tmp_path, first, second, other_job).cost
    assert shared is not None and shared.is_shared


def test_worlds_run_and_wait_over_the_job(tmp_path: Path) -> None:
    first = make_attempt(tmp_path, "a" * 32, claimed=10, install_seconds=4)
    second = make_attempt(tmp_path, "b" * 32, claimed=15, install_seconds=6)
    cancelled = make_status_row(
        id="c" * 32,
        status="cancelled",
        created_at=moment(0),
        claimed_at=None,
        finished_at=moment(20),
    )
    worlds = read_job(tmp_path, first, second, cancelled).worlds
    counts = [(count.seconds, count.running, count.waiting) for count in worlds]
    # The first start is second 0. Both waited before it.
    assert counts == [(0, 1, 2), (5, 2, 1), (10, 2, 0), (20, 1, 0), (25, 0, 0)]


def test_a_pods_unknown_time_stays_unknown() -> None:
    pod = PodStart(
        pod="app",
        machine=None,
        machine_found_seconds=1,
        pull_seconds=None,
        container_started_seconds=9,
        ready_seconds=12,
    )
    assert split_into_phases(pod) == {
        PodPhase.FIND_MACHINE: 1,
        PodPhase.PULL_IMAGE: None,
        PodPhase.START_CONTAINER: None,
        PodPhase.BECOME_READY: 3,
    }
