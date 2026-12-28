"""Each Harbor task must run and grade the scenario that its instruction describes."""

import re
from pathlib import Path

import pytest

from chatter_tasks.scenario import SCENARIOS
from chatter_tasks.world import KNOWN_HOST

TASKS = Path(__file__).parents[3] / "tasks"
CHATTER = [s for s in SCENARIOS.values() if s.task.startswith("chatter-")]


@pytest.mark.parametrize("scenario", CHATTER, ids=lambda scenario: scenario.task)
def test_task_files_name_one_scenario(scenario: object) -> None:
    task = next(s for s in CHATTER if s is scenario)
    folder = TASKS / task.task
    compose = (folder / "environment/docker-compose.yaml").read_text()
    grader = (folder / "tests/test.sh").read_text()
    assert re.findall(r"world serve (\S+)", compose) == [task.name]
    assert re.findall(r"grading (\S+)", grader) == [task.name]


@pytest.mark.parametrize(
    "host,known",
    [
        ("127.0.0.1:49152", True),
        ("app:8080", True),
        ("evil.test", False),
        ("127.0.0.1.evil.test:80", False),
        ("app:8080.evil.test", False),
    ],
)
def test_only_known_hosts_act_as_the_user(host: str, known: bool) -> None:
    assert bool(KNOWN_HOST.fullmatch(host)) is known
