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
    median_duration_seconds: float | None
    median_turns: float | None


class Stage(StrEnum):
    """What a running trial is busy with, in order."""

    STARTING = "starting"
    AGENT = "agent"
    GRADING = "grading"


class TokenUsage(BaseModel):
    input: int
    cached: int  # part of the input, billed at a lower price
    output: int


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
    duration_seconds: float | None  # from starting the environment to the grade
    turns: int | None
    tokens: TokenUsage | None
    stage: Stage | None  # null unless it is running and its progress was recorded


class Rollout(TrialSummary):
    """One try at a task. Harbor calls it a trial and keeps it in a job's folder."""

    job_id: str
    job_name: str


class LiveRollout(Rollout):
    """A rollout in progress. Turns, tokens and cost are what it has used so far."""

    latest_message: str | None  # what the agent last said, or the tool it last used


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
    seconds: float | None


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
    started_at: datetime | None
    action: ScreenAction | None
    outcome: StepOutcome
    problem: str | None  # the error text of a rejected or failed step
    screen_change: ScreenChange | None  # null when there is no pair of screenshots
    had_no_effect: bool  # input was sent, and nothing visible changed
    provider_seconds: float | None  # waiting for the model
    tool_seconds: float | None  # running its tool calls, which may overlap
    provider: str | None
    tokens: TokenUsage | None
    message: str | None
    reasoning: str | None
    tool_calls: list[ToolCall]
    screenshot_before: TrialFile | None  # what the model was looking at
    screenshot_after: TrialFile | None
    duration_seconds: float | None
    cost_usd: float | None
    terminal_error: str | None


class StageTime(BaseModel):
    name: str
    seconds: float


class Latency(BaseModel):
    count: int
    total_seconds: float
    median_seconds: float
    slowest_seconds: float


class ToolLatency(Latency):
    tool_name: str


class ContainerUsage(BaseModel):
    name: str
    cpu_seconds: float  # processor time used; two busy cores use 2 in a second
    peak_memory_bytes: int


class ResourceSample(BaseModel):
    """All of a trial's containers together, at one moment."""

    seconds: float  # since the trial's first sample
    cpu_cores: float  # average number of busy cores since the sample before
    memory_bytes: int


class StepUsage(BaseModel):
    """What the containers used during one step. Samples are a second apart, so for
    a shorter step this is an estimate."""

    step: int
    start_seconds: float  # on the same clock as the samples
    end_seconds: float
    cpu_seconds: float
    peak_memory_bytes: int


class ServiceNetworkUse(BaseModel):
    service: str
    received_bytes: float | None
    sent_bytes: float | None
    received_bytes_per_second: list[float | None]  # one for each moment
    sent_bytes_per_second: list[float | None]


class NetworkUse(BaseModel):
    seconds: list[float]  # the moments, since the first sample
    services: list[ServiceNetworkUse]


class ResourceUsage(BaseModel):
    peak_memory_bytes: int  # of all containers at the same moment
    cpu_seconds: float
    containers: list[ContainerUsage]
    samples: list[ResourceSample]
    network: NetworkUse | None  # null if it was not measured
    steps: list[StepUsage]  # empty when the run did not save when its steps started


class RunSetup(BaseModel):
    """What was run, so that two runs can be compared fairly."""

    agent: str
    agent_version: str | None
    model: str | None
    providers: dict[str, int]  # who served the model, and how many replies each
    settings: dict[str, JsonValue]  # such as the turn limit
    task_checksum: str | None  # changes whenever the task's files do


class Performance(BaseModel):
    """What a run took. Anything it did not record is null or left out."""

    setup: RunSetup
    stages: list[StageTime]
    model_latency: Latency | None
    tool_latency: Latency | None  # one entry for each step that used tools
    tools: list[ToolLatency]
    tokens: TokenUsage | None
    reasoning_tokens: int | None  # part of the output
    cost_usd: float | None
    resources: ResourceUsage | None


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
