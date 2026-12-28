"""What the API returns. A value the run did not record is null, never zero."""

from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, JsonValue


class TrialStatus(StrEnum):
    PASSED = "passed"
    FAILED = "failed"
    NO_RESULT = "no_result"
    RUNNING = "running"
    CANCELLED = "cancelled"


class JobState(StrEnum):
    RUNNING = "running"
    STOPPED = "stopped"  # never finished, and nothing has been written for a while
    FINISHED = "finished"


class StatusCounts(BaseModel):
    trials: int
    graded: int  # passed + failed: the only trials that say something about the agent
    passed: int
    failed: int
    no_result: int
    running: int
    cancelled: int


class RecordedCost(BaseModel):
    total_usd: float | None  # null when no trial recorded a cost
    trials_with_cost: int  # how many trials the total covers


class ResultGroup(BaseModel):
    """All of a job's trials with the same task, agent and model."""

    task: str
    agent: str
    model: str | None
    counts: StatusCounts
    cost: RecordedCost


class TrialSummary(BaseModel):
    name: str
    task: str
    agent: str
    model: str | None
    script: str | None  # what ran in place of a model, such as "nop"
    was_expected: bool | None  # for a script known to be meant to pass or to fail
    status: TrialStatus
    status_reason: str | None  # why there is no result
    reward: float | None
    cost_usd: float | None
    started_at: datetime | None
    duration_seconds: float | None


class Rollout(TrialSummary):
    """One try at a task. Harbor calls it a trial and keeps it in a job's folder."""

    job_id: str
    job_name: str


class CheckCounts(BaseModel):
    """Scripts that test the task itself, each judged by its latest graded run."""

    checks: int
    as_expected: int


class TaskSummary(BaseModel):
    environment: str
    name: str  # without the environment
    counts: StatusCounts  # of rollouts by a model; checks are counted apart
    checks: CheckCounts
    models: list[str]
    cost: RecordedCost
    last_started_at: datetime | None


class TaskDetail(TaskSummary):
    groups: list[ResultGroup]
    rollouts: list[Rollout]  # by a model, newest first
    check_rollouts: list[Rollout]  # by a script, newest first


class EnvironmentSummary(BaseModel):
    name: str
    tasks: list[TaskSummary]


class JobSummary(BaseModel):
    id: str
    name: str
    parent_folder: str
    state: JobState
    started_at: datetime | None
    planned_trials: int | None
    tasks: list[str]
    models: list[str]
    counts: StatusCounts
    cost: RecordedCost


class JobDetail(JobSummary):
    groups: list[ResultGroup]
    trials: list[Rollout]


class TrialFile(BaseModel):
    """A file by its path inside the trial's own folder or its attempt folder."""

    folder: Literal["trial", "attempt"]
    path: str


class RecordedException(BaseModel):
    type: str
    message: str


class TrialDetail(Rollout):
    instruction: str | None
    stop_reason: str | None
    rewards: dict[str, float] | None
    file_check: str | None  # what the desktop grader found, when there was one
    verifier_output: str | None
    exception: RecordedException | None
    step_count: int
    screenshots: Literal["none", "available", "missing"]
    files: list[TrialFile]


class ToolCall(BaseModel):
    tool_name: str
    arguments: JsonValue
    has_result: bool  # false when no result was saved; a result can itself be null
    result: JsonValue


class ScreenAction(BaseModel):
    """One mouse or keyboard action, in the screenshot's own pixels.

    A refused step has the action the agent asked for, which was never carried out.
    """

    kind: str
    x: int | None = None
    y: int | None = None
    to_x: int | None = None
    to_y: int | None = None
    text: str | None = None  # what was typed, or the key that was pressed
    scroll_steps: int | None = None


class ScreenRegion(BaseModel):
    left: int
    top: int
    width: int
    height: int


class ScreenChange(BaseModel):
    """How the screen differs before and after a step."""

    changed_pixels: int
    changed_share: float  # 0 to 1
    region: ScreenRegion | None  # null when nothing visible changed


class StepOutcome(StrEnum):
    DONE = "done"  # it was carried out; that says nothing about whether it helped
    REJECTED = "rejected"  # the harness refused it, so the world never saw it
    FAILED = "failed"  # it ran and returned an error
    UNKNOWN = "unknown"


class Step(BaseModel):
    number: int
    action: ScreenAction | None
    outcome: StepOutcome
    problem: str | None  # the error text of a rejected or failed step
    screen_change: ScreenChange | None  # null when there is no pair of screenshots
    had_no_effect: bool  # input was sent, and nothing visible changed
    provider_seconds: float | None
    message: str | None
    reasoning: str | None
    tool_calls: list[ToolCall]
    screenshot_before: TrialFile | None  # what the model was looking at
    screenshot_after: TrialFile | None
    duration_seconds: float | None
    cost_usd: float | None
    terminal_error: str | None


class Suspect(StrEnum):
    """Where to look first. It is a lead drawn from the evidence, not a verdict."""

    NONE = "none"
    AGENT = "agent"
    ENVIRONMENT = "environment"
    MODEL_PROVIDER = "model_provider"
    UNCLEAR = "unclear"


class CheckState(StrEnum):
    OK = "ok"
    WARNING = "warning"
    PROBLEM = "problem"
    NOT_RECORDED = "not_recorded"


class HealthCheck(BaseModel):
    name: str
    state: CheckState
    detail: str


class Lead(BaseModel):
    """Something worth looking at, with the steps where it happened."""

    title: str
    detail: str
    steps: list[int]


class WorldChange(BaseModel):
    """One row that differs between the saved start and end of the world."""

    table: str
    kind: Literal["added", "removed", "changed"]
    before: dict[str, JsonValue]
    after: dict[str, JsonValue]
    has_contents: bool  # false when only a fingerprint of the row was saved
    seen_in_passing_runs: bool | None  # null when no passing run can be compared


class GradeDifference(BaseModel):
    subject: str
    wanted: str
    actual: str


class Diagnosis(BaseModel):
    suspect: Suspect
    headline: str
    explanation: str
    checks: list[HealthCheck]
    leads: list[Lead]
    world_changes: list[WorldChange] | None  # null when the world was not saved
    grade_differences: list[GradeDifference]
    grade_gap: str | None  # what the grader did not say about a failure


class StepPage(BaseModel):
    offset: int
    total_steps: int
    has_unreadable_lines: bool  # such as a last line that is still being written
    steps: list[Step]


class JobEvent(BaseModel):
    """A snapshot, or one change since the event before it."""

    kind: Literal["snapshot", "trial", "job"]
    job_state: JobState
    trial_name: str | None = None
    trial_status: TrialStatus | None = None  # null when the trial's folder is gone
