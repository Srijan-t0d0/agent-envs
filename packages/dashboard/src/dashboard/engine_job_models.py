"""What the API returns about one job of the rollout engine.

Seconds on a time axis count from the job's first start. Null means "not measured".
"""

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel

from dashboard.engine_models import AttemptStage, AttemptStatus, AttemptSummary


class JobWindow(BaseModel):
    """From the first attempt that left the queue to the last that ended, or to now."""

    started_at: datetime
    ended_at: datetime
    seconds: float
    is_running: bool


class WorldCount(BaseModel):
    """How many attempts ran and waited from this moment until the next one."""

    seconds: float
    running: int
    waiting: int


class StageBar(BaseModel):
    stage: AttemptStage
    start_seconds: float
    seconds: float  # so far, if it has not ended
    has_ended: bool


class AttemptBars(BaseModel):
    """One attempt on the job's time axis. Time before the job's start is cut off."""

    attempt_id: str
    stages: list[StageBar]


class TypicalTime(BaseModel):
    median_seconds: float
    slow_seconds: float
    is_percentile: bool  # false: slow_seconds is the slowest, as there are too few


class StepSummary(TypicalTime):
    """One step over the attempts that finished it."""

    stage: AttemptStage
    name: str
    attempts: int


class StageTotal(BaseModel):
    """One stage, over all finished attempts together. The queue is left out."""

    stage: AttemptStage
    seconds: float
    share: float


class PodPhase(StrEnum):
    """In the order they happen, from the pod's creation until it is ready."""

    FIND_MACHINE = "Find a machine"
    PULL_IMAGE = "Pull the image"
    START_CONTAINER = "Start the container"
    BECOME_READY = "Become ready"


class PodPhaseTime(BaseModel):
    phase: PodPhase
    seconds: float | None


class PodPhaseSummary(BaseModel):
    phase: PodPhase
    time: TypicalTime | None  # null if Kubernetes never said
    average_seconds: float | None  # unlike medians, averages add up to a whole


class ServicePods(BaseModel):
    """The pods of one service, such as the database, over all attempts."""

    service: str
    pods: int
    pods_not_ready: int  # those that never said they were ready
    phases: list[PodPhaseSummary]
    until_ready: TypicalTime | None


class SlowPod(BaseModel):
    attempt_id: str
    service: str
    machine: str | None
    phases: list[PodPhaseTime]
    ready_seconds: float


class MachinePods(BaseModel):
    machine: str | None  # null for the pods whose machine was not saved
    pods: int


class PodReport(BaseModel):
    services: list[ServicePods]
    slowest: list[SlowPod]
    machines: list[MachinePods]


class ComputerUsage(BaseModel):
    """A machine of the cluster, or the engine's own computer.

    The lists have one value for each of the report's moments.
    """

    name: str
    type: str | None
    cpu_total_cores: float | None
    memory_total_bytes: float | None
    cpu_used_cores: list[float | None]
    memory_used_bytes: list[float | None]


class MachineReport(BaseModel):
    seconds: list[float]
    machines: list[ComputerUsage]  # empty on local Docker
    engine_host: ComputerUsage | None
    most_pods_running: int | None
    most_pods_pending: int | None


class JobCost(BaseModel):
    """An estimate: the hours that were measured times the prices."""

    estimated_usd: float
    usd_per_graded_attempt: float | None
    machine_hours: float
    measured_seconds: float  # without the gaps in which nothing was measured
    is_shared: bool  # another job ran at the same time, so the cost covers both


class WarningGroup(BaseModel):
    """Kubernetes warnings with the same reason."""

    reason: str
    count: int
    attempts: int
    objects: list[str]
    latest_message: str
    latest_at: datetime


class AttemptProblem(BaseModel):
    """An attempt that broke or was run again. A failed task alone is not a problem."""

    attempt_id: str
    status: AttemptStatus
    problem: str | None
    retried_as: str | None


class EngineJobReport(BaseModel):
    window: JobWindow | None  # null until an attempt has left the queue
    graded: int
    graded_per_hour: float | None
    most_running: int
    working_share: float | None  # null if no agent saved its turns
    worlds: list[WorldCount]
    waterfall: list[AttemptBars]  # in the order in which they left the queue
    stages: list[StageTotal]
    steps: list[StepSummary]
    pods: PodReport | None
    machines: MachineReport | None
    cost: JobCost | None
    warnings: list[WarningGroup] | None
    problems: list[AttemptProblem]
    attempts: list[AttemptSummary]  # newest first
