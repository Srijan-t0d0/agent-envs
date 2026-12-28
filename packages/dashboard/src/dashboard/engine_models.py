"""What the API returns about the rollout engine's queue and attempts."""

from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from dashboard.models import Performance, Stage

ATTEMPT_ID_PATTERN = r"^[0-9a-f]{32}$"


class AttemptStatus(StrEnum):
    """The engine's own statuses. Only TASK_FAILED says that the agent failed."""

    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    TASK_FAILED = "task_failed"
    AGENT_ERROR = "agent_error"  # the agent's program ended early
    MODEL_ERROR = "model_error"  # the call to the model failed
    SETUP_ERROR = "setup_error"  # the world did not start
    EXECUTION_ERROR = "execution_error"  # the run broke while the agent worked
    VERIFICATION_ERROR = "verification_error"  # nobody knows the grade
    CANCELLED = "cancelled"
    INTERRUPTED = "interrupted"  # the engine stopped first
    NEEDS_ATTENTION = "needs_attention"  # something may still be running


class EngineConnection(BaseModel):
    is_connected: bool  # whether the dashboard was started with --engine


class AttemptReference(BaseModel):
    attempt_id: str = Field(pattern=ATTEMPT_ID_PATTERN)


class AttemptSummary(BaseModel):
    id: str
    job_id: str
    task: str
    agent: str
    model: str | None
    script: str | None
    repeat_index: int
    retry_of: str | None  # the attempt that this one runs again
    status: AttemptStatus
    stage: Stage | None  # null unless it is running
    is_cancel_requested: bool
    created_at: datetime | None
    started_at: datetime | None
    duration_seconds: float | None
    cost_usd: float | None
    reward: float | None


class QueueOverview(BaseModel):
    root: str  # the engine's folder, for the commands that a reader has to run
    attempts: list[AttemptSummary]  # newest first


class AttemptDetail(AttemptSummary):
    instruction: str | None
    stop_reason: str | None
    problem: str | None  # what went wrong when it was not the agent
    leftovers: list[str]  # what the engine could not stop or remove
    agent_output: str | None  # what a script or the agent's program printed
    grader_output: str | None
    screenshots: Literal["none", "available", "missing"]
    files: list[str]  # paths inside the attempt's folder


class TimeSpan(BaseModel):
    start_seconds: float  # since the engine took the attempt from the queue
    seconds: float


class TimelineStep(BaseModel):
    name: str
    spans: list[TimeSpan]  # more than one if it was done in parts
    seconds: float  # all spans together
    has_failed: bool
    is_longest: bool  # of all steps after the wait in the queue


class AttemptStage(StrEnum):
    """In the order they happen. The next one starts where the one before ends."""

    QUEUE = "Queue"
    START_WORLD = "Start world"
    PREPARE_AGENT = "Prepare agent"
    AGENT_WORKS = "Agent works"
    GRADE = "Grade"
    CLEAN_UP = "Clean up"


class TimelineStage(BaseModel):
    name: AttemptStage
    start_seconds: float
    seconds: float | None  # null until it has ended
    steps: list[TimelineStep]  # only those that have ended
    unmeasured: list[TimeSpan]  # time that no step covers
    unmeasured_seconds: float | None  # null until the stage has ended


class PodStart(BaseModel):
    """Seconds since the pod was created, or null where Kubernetes did not say."""

    pod: str
    machine_found_seconds: float | None
    pull_seconds: float | None  # the pull alone; 0 if the image was already there
    container_started_seconds: float | None
    ready_seconds: float | None


class AttemptTimeline(BaseModel):
    stages: list[TimelineStage]
    total_seconds: float | None  # without the queue; null until it has finished
    has_steps: bool  # false for an attempt from before steps were saved
    saves_turns: bool  # false for an agent that is a script, such as the solution
    pods: list[PodStart]


class AttemptPerformance(Performance):
    timeline: AttemptTimeline


class StepSummary(BaseModel):
    """One step over the attempts that finished it."""

    stage: AttemptStage
    name: str
    attempts: int
    median_seconds: float
    slow_seconds: float
    is_percentile: bool  # false: slow_seconds is the slowest, as there are too few


class EngineJobReport(BaseModel):
    working_share: float | None  # null if no agent saved its turns
    steps: list[StepSummary]
    graded: int
    graded_per_hour: float | None
    most_running: int
    broken_worlds: int
    attempts: list[AttemptSummary]  # newest first


class UnpaidAgent(StrEnum):
    """Who can do a task without calling a paid model."""

    SOLUTION = "solution"  # the task's own solution
    NOTHING = "nothing"
    PYTHON = "python"  # a fixed Python file
    TOOLS = "tools"  # the last three follow a script of fixed replies
    VISUAL = "visual"
    DESKTOP = "desktop"


class TaskChoice(BaseModel):
    path: str
    name: str
    scripts: dict[UnpaidAgent, list[str]]


class JobChoices(BaseModel):
    tasks: list[TaskChoice]


class JobRequest(BaseModel):
    """Paths are relative to the repository. An unknown field is refused, so a model
    or an approved cost cannot be slipped in."""

    model_config = ConfigDict(extra="forbid")

    tasks: list[str] = Field(min_length=1)
    agent: UnpaidAgent
    scripts: dict[str, str] = {}  # by task path, for an agent that needs one
    repeats: int = Field(ge=1, le=100, strict=True)


class JobReference(BaseModel):
    job_id: str
