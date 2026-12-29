"""What a whole cluster says about its machines, its pods and what goes wrong in it."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from rollout_engine.evidence.computer_usage import ComputerUsage
from rollout_engine.node_exporter import MachineLoad
from rollout_engine.world import read_attempt_id

# Events hold text from outside, such as what a task's own programs printed.
LONGEST_MESSAGE = 1024


@dataclass(frozen=True, kw_only=True)
class Machine(ComputerUsage, MachineLoad):
    name: str
    type: str | None  # as its cloud calls it, such as m7g.xlarge


@dataclass(frozen=True)
class PodCounts:
    pending: int
    running: int


@dataclass(frozen=True)
class ClusterWarning:
    event_id: str
    last_seen_at: datetime | None
    attempt_id: str | None  # None if it is not about an attempt's world
    object: str
    reason: str
    message: str
    count: int


class ClusterStateReader(Protocol):
    async def read_machines(self) -> list[Machine]: ...

    async def count_pods(self) -> PodCounts:
        """Only the pods of attempts, whichever engine started them."""

    async def list_warnings(self) -> list[ClusterWarning]:
        """The warnings that the cluster still remembers."""


def read_warning(event: dict[str, Any]) -> ClusterWarning:
    """Takes an event as Kubernetes sends it.

    There are two ways to say how often it happened: the scheduler writes a "series".
    """
    about = event["involvedObject"]
    series = event.get("series") or {}
    last_seen_at = (
        series.get("lastObservedTime")
        or event.get("lastTimestamp")
        or event.get("eventTime")
    )
    return ClusterWarning(
        event_id=event["metadata"]["uid"],
        last_seen_at=datetime.fromisoformat(last_seen_at) if last_seen_at else None,
        attempt_id=read_attempt_id(event["metadata"]["namespace"]),
        object=f"{about.get('kind', '').lower()}/{about.get('name', '')}",
        reason=event.get("reason") or "",
        message=(event.get("message") or "")[:LONGEST_MESSAGE],
        count=series.get("count") or event.get("count") or 1,
    )
