"""A step is recorded however it ends, and recording never ends an attempt."""

import json
from pathlib import Path

import pytest

from rollout_engine.evidence.steps import Step, step_timed


def test_a_step_that_fails_is_still_recorded(tmp_path: Path) -> None:
    with step_timed(tmp_path, Step.BUILD_HARNESS):
        pass
    with pytest.raises(ValueError), step_timed(tmp_path, Step.INSTALL_HARNESS):
        raise ValueError
    lines = (tmp_path / "steps.jsonl").read_text().splitlines()
    assert [(step["name"], step["has_failed"]) for step in map(json.loads, lines)] == [
        ("build-harness", False),
        ("install-harness", True),
    ]


def test_a_failure_to_write_does_not_reach_the_step(tmp_path: Path) -> None:
    with step_timed(tmp_path / "no such folder", Step.BUILD_HARNESS):
        pass
