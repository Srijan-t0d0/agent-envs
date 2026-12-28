"""Our own rules for where an engine attempt's time went."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from test_engine import FakeQueue, make_status_row

from dashboard.attempt_store import AttemptStore
from dashboard.engine_models import AttemptStage, AttemptTimeline, EngineJobReport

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
    assert (report.graded, report.broken_worlds) == (3, 1)
    assert report.graded_per_hour == pytest.approx(3 / (70 / 3600))
    assert report.most_running == 2
    (install,) = (step for step in report.steps if step.name == "Install the harness")
    assert (install.attempts, install.median_seconds) == (2, 5)
    assert (install.slow_seconds, install.is_percentile) == (6, False)
