"""Lays out an engine attempt's time: its stages, their steps, and what is not measured.

The engine saves the steps it takes itself. The rest is worked out here: the wait in the
queue from the queue's row, and the agent's part from the agent's own log.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import pairwise
from pathlib import Path

from dashboard.engine_models import (
    AttemptStage,
    AttemptTimeline,
    PodStart,
    TimelineStage,
    TimelineStep,
    TimeSpan,
)
from dashboard.engine_queue import QueueRow
from dashboard.files import read_json_lines
from dashboard.json_values import number_or_none, text_or_none, time_or_none
from dashboard.models import Step

WAIT_IN_QUEUE = "wait-in-queue"
START_HARNESS = "start-harness"
CALL_MODEL = "call-model"
RUN_TOOLS = "run-tools"

# By the engine's name, or by ours for a step that is worked out here.
STEPS = {
    WAIT_IN_QUEUE: (AttemptStage.QUEUE, "Wait for a free place"),
    "build-images": (AttemptStage.START_WORLD, "Build images"),
    "push-images": (AttemptStage.START_WORLD, "Push images"),
    "create-pods": (AttemptStage.START_WORLD, "Create pods"),
    "start-containers": (AttemptStage.START_WORLD, "Start containers, until healthy"),
    "wait-until-healthy": (AttemptStage.START_WORLD, "Wait until healthy"),
    "build-harness": (AttemptStage.PREPARE_AGENT, "Build the harness"),
    "copy-harness": (AttemptStage.PREPARE_AGENT, "Copy the harness in"),
    "install-harness": (AttemptStage.PREPARE_AGENT, "Install the harness"),
    START_HARNESS: (AttemptStage.PREPARE_AGENT, "Start the harness"),
    CALL_MODEL: (AttemptStage.AGENT_WORKS, "Wait for the model"),
    RUN_TOOLS: (AttemptStage.AGENT_WORKS, "Run tools"),
    "stop-agent": (AttemptStage.GRADE, "Stop the agent"),
    "save-state": (AttemptStage.GRADE, "Save the state"),
    "run-grader": (AttemptStage.GRADE, "Run the grader"),
    "delete-world": (AttemptStage.CLEAN_UP, "Delete the world"),
}
# These are scripts, not a loop of turns, so they leave no log of turns.
AGENTS_WITHOUT_TURNS = {"solution", "nothing", "python"}


@dataclass(frozen=True)
class Interval:
    """A part of a step."""

    key: str
    start: datetime
    end: datetime
    has_failed: bool = False

    @property
    def seconds(self) -> float:
        return (self.end - self.start).total_seconds()


def read_timeline(row: QueueRow, folder: Path, turns: list[Step]) -> AttemptTimeline:
    recorded = _read_recorded_steps(folder)
    turns = [turn for turn in turns if turn.started_at]
    saves_turns = row.agent["kind"] not in AGENTS_WITHOUT_TURNS
    starts = _find_stage_starts(row, folder, recorded, turns, saves_turns)
    intervals = [
        *_find_queue_wait(row),
        *recorded,
        *_find_harness_start(recorded, turns),
        *_split_turns(turns),
    ]
    # The axis starts when the engine took the attempt: a queue can be far longer.
    zero = row.started_at or row.created_at
    if zero is None:
        stages = []
    else:
        # Without the engine's steps, the longest of the others would mean nothing.
        longest = _find_longest(intervals) if recorded else None
        stages = _lay_out_stages(starts, row.finished_at, intervals, longest, zero)
    return AttemptTimeline(
        stages=stages,
        total_seconds=(row.finished_at - row.started_at).total_seconds()
        if row.started_at and row.finished_at
        else None,
        has_steps=bool(recorded),
        saves_turns=saves_turns,
        pods=_read_pods(folder),
    )


def _read_recorded_steps(folder: Path) -> list[Interval]:
    intervals = []
    for record in read_json_lines(folder / "steps.jsonl"):
        started_at = time_or_none(record.get("started_at"))
        seconds = number_or_none(record.get("seconds"))
        key = str(record.get("name"))
        if key in STEPS and started_at and seconds is not None:
            end = started_at + timedelta(seconds=seconds)
            has_failed = record.get("has_failed") is True
            intervals.append(Interval(key, started_at, end, has_failed))
    return intervals


def _split_turns(turns: list[Step]) -> list[Interval]:
    """In each turn the model answers first, and then its tool calls run."""
    parts = []
    for turn in turns:
        assert turn.started_at is not None
        answered_at = turn.started_at + timedelta(seconds=turn.provider_seconds or 0)
        if turn.provider_seconds is not None:
            parts.append(Interval(CALL_MODEL, turn.started_at, answered_at))
        if turn.tool_calls and turn.tool_seconds is not None:
            ended_at = answered_at + timedelta(seconds=turn.tool_seconds)
            parts.append(Interval(RUN_TOOLS, answered_at, ended_at))
    return parts


def _find_turn_end(turn: Step) -> datetime:
    assert turn.started_at is not None
    seconds = turn.duration_seconds
    if seconds is None:
        seconds = (turn.provider_seconds or 0) + (turn.tool_seconds or 0)
    return turn.started_at + timedelta(seconds=seconds)


def _find_queue_wait(row: QueueRow) -> list[Interval]:
    if row.created_at is None or row.started_at is None:
        return []
    return [Interval(WAIT_IN_QUEUE, row.created_at, row.started_at)]


def _find_harness_start(recorded: list[Interval], turns: list[Step]) -> list[Interval]:
    """The engine starts the harness as soon as the last file is in the container."""
    copied = [step.end for step in recorded if step.key == "copy-harness"]
    if not copied or not turns:
        return []
    first_turn_at = turns[0].started_at
    # The container's clock wrote the turn, so it may be slightly behind ours.
    if first_turn_at is None or first_turn_at < max(copied):
        return []
    return [Interval(START_HARNESS, max(copied), first_turn_at)]


def _find_stage_starts(
    row: QueueRow,
    folder: Path,
    recorded: list[Interval],
    turns: list[Step],
    saves_turns: bool,
) -> dict[AttemptStage, datetime]:
    """The stages that have started, in order."""
    events = {
        event.get("event"): time_or_none(event.get("at"))
        for event in read_json_lines(folder / "progress.jsonl")
    }
    agent_started_at = events.get("agent-start")
    agent_ended_at = events.get("agent-end") or _find_start(recorded, "stop-agent")
    first_turn_at = turns[0].started_at if turns else None
    if agent_ended_at and turns:
        agent_ended_at = _find_turn_end(turns[-1])
    starts = {
        AttemptStage.QUEUE: row.created_at,
        AttemptStage.START_WORLD: row.started_at,
        AttemptStage.PREPARE_AGENT: agent_started_at if saves_turns else None,
        AttemptStage.AGENT_WORKS: first_turn_at if saves_turns else agent_started_at,
        AttemptStage.GRADE: agent_ended_at,
        AttemptStage.CLEAN_UP: _find_start(recorded, "delete-world"),
    }
    return {stage: start for stage, start in starts.items() if start}


def _find_start(recorded: list[Interval], key: str) -> datetime | None:
    return next((step.start for step in recorded if step.key == key), None)


def _lay_out_stages(
    starts: dict[AttemptStage, datetime],
    finished_at: datetime | None,
    intervals: list[Interval],
    longest: str | None,
    zero: datetime,
) -> list[TimelineStage]:
    stages = []
    for (stage, start), (_, end) in pairwise([*starts.items(), (None, finished_at)]):
        if stage is None or start is None:
            continue
        inside = [step for step in intervals if STEPS[step.key][0] is stage]
        gaps = _find_gaps(inside, start, end, zero) if end else []
        stages.append(
            TimelineStage(
                name=stage,
                start_seconds=(start - zero).total_seconds(),
                seconds=(end - start).total_seconds() if end else None,
                steps=_group_parts(inside, zero, longest),
                unmeasured=gaps,
                unmeasured_seconds=sum(gap.seconds for gap in gaps) if end else None,
            )
        )
    return stages


def _find_longest(intervals: list[Interval]) -> str | None:
    seconds = _add_seconds_by_step(
        [step for step in intervals if step.key != WAIT_IN_QUEUE]
    )
    return max(seconds, key=lambda key: seconds[key], default=None)


def _add_seconds_by_step(intervals: list[Interval]) -> dict[str, float]:
    seconds: dict[str, float] = {}
    for step in intervals:
        seconds[step.key] = seconds.get(step.key, 0) + step.seconds
    return seconds


def _group_parts(
    intervals: list[Interval], zero: datetime, longest: str | None
) -> list[TimelineStep]:
    return [
        TimelineStep(
            name=STEPS[key][1],
            spans=[
                _make_span(step.start, step.end, zero)
                for step in intervals
                if step.key == key
            ],
            seconds=seconds,
            has_failed=any(step.has_failed for step in intervals if step.key == key),
            is_longest=key == longest,
        )
        for key, seconds in _add_seconds_by_step(intervals).items()
    ]


def _find_gaps(
    intervals: list[Interval], start: datetime, end: datetime, zero: datetime
) -> list[TimeSpan]:
    """The time from start to end that no step covers."""
    gaps = []
    covered_until = start
    for step in sorted(intervals, key=lambda step: step.start):
        if covered_until < step.start < end:
            gaps.append(_make_span(covered_until, step.start, zero))
        covered_until = max(covered_until, step.end)
    if covered_until < end:
        gaps.append(_make_span(covered_until, end, zero))
    return gaps


def _make_span(start: datetime, end: datetime, zero: datetime) -> TimeSpan:
    return TimeSpan(
        start_seconds=(start - zero).total_seconds(),
        seconds=(end - start).total_seconds(),
    )


def _read_pods(folder: Path) -> list[PodStart]:
    return [
        PodStart(
            pod=str(record.get("pod")),
            machine=text_or_none(record.get("machine")),
            machine_found_seconds=number_or_none(record.get("machine_found_seconds")),
            pull_seconds=number_or_none(record.get("pull_seconds")),
            container_started_seconds=number_or_none(
                record.get("container_started_seconds")
            ),
            ready_seconds=number_or_none(record.get("ready_seconds")),
        )
        for record in read_json_lines(folder / "pods.jsonl")
    ]
