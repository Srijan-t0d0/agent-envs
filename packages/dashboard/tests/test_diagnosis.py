"""Our own rules for what changed in a run and where to look first."""

from pathlib import Path
from typing import Any

import pytest
from PIL import Image
from test_dashboard import write_json

from dashboard.diagnosis import diagnose
from dashboard.files import find_file_inside, list_files_except_images
from dashboard.health_checks import UNRESPONSIVE_COUNT
from dashboard.models import (
    CheckState,
    ScreenAction,
    Step,
    StepOutcome,
    Suspect,
    TrialDetail,
    TrialFile,
    TrialStatus,
)
from dashboard.run_record import RunRecord
from dashboard.screen_changes import add_screen_changes
from dashboard.step_outcome import read_outcome, read_screen_action
from dashboard.world_changes import (
    describe_unusual_changes,
    mark_seen_in_passing_runs,
    read_world_changes,
)


def make_step(number: int = 1, **fields: Any) -> Step:
    defaults: dict[str, Any] = dict.fromkeys(Step.model_fields)
    return Step.model_validate(
        defaults
        | {
            "number": number,
            "outcome": StepOutcome.DONE,
            "had_no_effect": False,
            "tool_calls": [],
        }
        | fields
    )


def make_trial(status: TrialStatus, **fields: Any) -> TrialDetail:
    defaults: dict[str, Any] = dict.fromkeys(TrialDetail.model_fields)
    return TrialDetail.model_construct(**(defaults | {"status": status} | fields))


def choose_suspect(
    trial: TrialDetail,
    steps: list[Step],
    agent_summary: dict[str, Any] | None = None,
) -> Suspect:
    return diagnose(RunRecord(trial, steps, agent_summary)).suspect


def test_agent_is_suspected_only_when_nothing_else_stands_out() -> None:
    failed = make_trial(TrialStatus.FAILED, reward=0)
    few = [make_step(n, had_no_effect=True) for n in range(1, UNRESPONSIVE_COUNT)]
    many = [*few, make_step(UNRESPONSIVE_COUNT, had_no_effect=True)]
    assert choose_suspect(failed, few) is Suspect.AGENT
    assert choose_suspect(failed, many) is Suspect.UNCLEAR
    assert choose_suspect(failed, []) is Suspect.UNCLEAR


def test_outage_or_script_is_not_blamed_on_the_agent() -> None:
    failed = make_trial(TrialStatus.FAILED, reward=0)
    scripted = make_trial(
        TrialStatus.FAILED, reward=0, script="bad/near-miss", was_expected=True
    )
    outage_log = "True gitea_unreachable: ConnectError"
    diagnosis = diagnose(RunRecord(scripted, [], script_log=outage_log))
    assert diagnosis.suspect is Suspect.ENVIRONMENT
    assert choose_suspect(scripted, []) is Suspect.NONE
    solution = make_trial(
        TrialStatus.FAILED, reward=0, script="good/solution", was_expected=False
    )
    assert choose_suspect(solution, []) is Suspect.ENVIRONMENT
    cheat = make_trial(TrialStatus.PASSED, reward=1, script="nop", was_expected=False)
    assert choose_suspect(cheat, []) is Suspect.ENVIRONMENT
    assert choose_suspect(failed, [make_step()]) is Suspect.AGENT


@pytest.mark.parametrize(
    ("output", "gap"),
    [
        ("files=True", "so the Chatter half failed"),
        ("files=False", "whether the Chatter half passed"),
        ("grade=False", "which rule failed"),
    ],
)
def test_what_the_grader_left_out_is_said(output: str, gap: str) -> None:
    failed = make_trial(TrialStatus.FAILED, reward=0, verifier_output=output)
    diagnosis = diagnose(RunRecord(failed, [make_step()], world_changes=[]))
    assert gap in (diagnosis.grade_gap or "")


def test_refused_action_keeps_where_the_agent_aimed() -> None:
    arguments = '{"kind": "click", "x": 500, "y": 500, "text": ""}'
    tool_call = {"function": {"name": "computer_action", "arguments": arguments}}
    event = {
        "parsed_action": None,
        "pixel_coordinates": {"x": 640, "y": 360},
        "reply": {"tool_calls": [tool_call]},
    }
    action = read_screen_action(event)
    assert action is not None
    assert (action.kind, action.x, action.y) == ("click", 640, 360)


def test_run_without_a_grade_is_not_blamed_on_the_agent() -> None:
    ungraded = make_trial(TrialStatus.NO_RESULT)
    refused = make_trial(
        TrialStatus.NO_RESULT, verifier_output="not graded: Gitea was unreachable"
    )
    provider_error = {"error": {"phase": "provider", "type": "TimeoutError"}}
    assert choose_suspect(ungraded, [make_step()]) is Suspect.ENVIRONMENT
    assert choose_suspect(refused, []) is Suspect.ENVIRONMENT
    assert (
        choose_suspect(ungraded, [make_step()], provider_error)
        is Suspect.MODEL_PROVIDER
    )


@pytest.mark.parametrize(
    ("event", "outcome", "problem"),
    [
        (
            {"execution": {"status": "rejected", "error": "bad"}},
            StepOutcome.REJECTED,
            "bad",
        ),
        (
            {"execution": {"status": "exception", "error": "boom"}},
            StepOutcome.FAILED,
            "boom",
        ),
        ({"execution": {"status": "operation_returned"}}, StepOutcome.DONE, None),
        ({"execution": {"status": "not_dispatched"}}, StepOutcome.UNKNOWN, None),
        (
            {"results": ['{"ok": false, "error": "no_channel"}']},
            StepOutcome.FAILED,
            "no_channel",
        ),
        ({"results": ['{"ok": true}']}, StepOutcome.DONE, None),
    ],
)
def test_step_outcome(
    event: dict[str, Any], outcome: StepOutcome, problem: str | None
) -> None:
    assert read_outcome(event) == (outcome, problem)


@pytest.mark.parametrize(
    ("changed_size", "kind", "text", "had_no_effect"),
    [
        ((2, 10), "click", None, True),  # a blinking cursor
        ((20, 10), "click", None, False),
        ((0, 0), "wait", None, False),  # waiting is not meant to change anything
        ((0, 0), "press", "Enter", True),
        ((0, 0), "press", "Control+C", False),  # copying shows nothing
    ],
)
def test_input_without_effect(
    tmp_path: Path,
    changed_size: tuple[int, int],
    kind: str,
    text: str | None,
    had_no_effect: bool,
) -> None:
    before = Image.new("RGB", (100, 100), "white")
    after = before.copy()
    after.paste("black", (30, 40, 30 + changed_size[0], 40 + changed_size[1]))
    before.save(tmp_path / "before.png")
    after.save(tmp_path / "after.png")
    step = make_step(
        action=ScreenAction(kind=kind, text=text),
        screenshot_before=TrialFile(folder="trial", path="before.png"),
        screenshot_after=TrialFile(folder="trial", path="after.png"),
    )
    [compared] = add_screen_changes([step], lambda file: tmp_path / file.path)
    assert compared.had_no_effect is had_no_effect
    if changed_size == (20, 10):
        assert compared.screen_change and compared.screen_change.region
        region = compared.screen_change.region
        assert (region.left, region.top, region.width, region.height) == (
            30,
            40,
            20,
            10,
        )


def test_world_changes_mark_tables_no_passing_run_touched(tmp_path: Path) -> None:
    draft = {"id": 1, "text": "hi"}
    start: dict[str, Any] = {
        "tables": {"draft": [], "saved_item": []},
        "rows": {"draft": []},
    }
    end = {
        "tables": {"draft": ["a"], "saved_item": ["b"]},
        "rows": {"draft": [draft]},
    }
    write_json(tmp_path / "baseline.json", start)
    assert read_world_changes(tmp_path) is None  # not the same as "nothing changed"
    write_json(tmp_path / "final-state.json", end)
    changes = read_world_changes(tmp_path)
    assert changes is not None
    draft_change, saved_change = changes
    assert (draft_change.table, draft_change.has_contents) == ("draft", True)
    assert (saved_change.table, saved_change.has_contents) == ("saved_item", False)
    marked = mark_seen_in_passing_runs(changes, [[draft_change]])
    assert [change.seen_in_passing_runs for change in marked] == [True, False]
    unmarked = mark_seen_in_passing_runs(changes, [])
    assert [change.seen_in_passing_runs for change in unmarked] == [None, None]


def test_run_is_compared_with_every_passing_run(tmp_path: Path) -> None:
    write_json(tmp_path / "baseline.json", {"messages": []})
    messages = [{"channel_id": "C1", "ts": ts} for ts in (1, 2)]
    write_json(tmp_path / "final-state.json", {"messages": messages})
    two_messages = read_world_changes(tmp_path) or []
    one_message = two_messages[:1]
    assert describe_unusual_changes([], [one_message, two_messages]) == [
        "message: 0 added, passing runs 1 to 2"
    ]
    assert describe_unusual_changes(one_message, [one_message, two_messages]) == []
    assert describe_unusual_changes(two_messages, []) == []


def test_hidden_files_are_not_listed_or_served(tmp_path: Path) -> None:
    (tmp_path / ".observer-password").write_text("secret")
    (tmp_path / "log.txt").write_text("log")
    assert "password" not in str(list_files_except_images(tmp_path))
    assert find_file_inside(tmp_path, ".observer-password") is None
    assert find_file_inside(tmp_path, "log.txt") is not None


def test_a_running_trial_is_not_blamed_for_having_no_grade() -> None:
    running = make_trial(TrialStatus.RUNNING)
    checks = diagnose(RunRecord(running, [make_step()], None)).checks
    grader = next(check for check in checks if check.name == "Grader finished")
    assert grader.state is CheckState.NOT_RECORDED
