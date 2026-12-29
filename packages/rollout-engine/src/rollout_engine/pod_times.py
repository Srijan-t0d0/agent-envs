"""Where a pod runs and how long it took to start, as far as Kubernetes says.

Kubernetes gives its times in whole seconds, except the time that a pull took.
"""

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any

SECONDS_PER_UNIT = {"h": 3600, "m": 60, "s": 1, "ms": 1e-3, "µs": 1e-6}
DURATION = r"(?:\d+(?:\.\d+)?(?:h|ms|µs|m|s))+"


@dataclass(frozen=True)
class PodTimes:
    """Seconds since the pod was created. What Kubernetes does not say is None."""

    machine: str | None
    machine_found_seconds: float | None
    pull_seconds: float | None  # the pull alone; 0 if the machine had the image
    container_started_seconds: float | None
    ready_seconds: float | None


def read_pod_times(pod: Any, event_messages: list[str]) -> PodTimes:
    """Takes a pod with one container, as the Kubernetes SDK returns it."""

    def seconds_until(moment: datetime | None) -> float | None:
        if moment is None:
            return None
        return float((moment - pod.metadata.creation_timestamp).total_seconds())

    became_true = {
        condition.type: condition.last_transition_time
        for condition in pod.status.conditions or []
        if condition.status == "True"
    }
    running = [
        container.state.running.started_at
        for container in pod.status.container_statuses or []
        if container.state.running is not None
    ]
    return PodTimes(
        machine=pod.spec.node_name,
        machine_found_seconds=seconds_until(became_true.get("PodScheduled")),
        pull_seconds=read_pull_seconds(event_messages),
        container_started_seconds=seconds_until(running[0] if running else None),
        ready_seconds=seconds_until(became_true.get("Ready")),
    )


def read_pull_seconds(event_messages: list[str]) -> float | None:
    """Only the message of the "Pulled" event says how long the pull took."""
    for message in event_messages:
        if "already present on machine" in message:
            return 0
        if found := re.search(
            rf"^Successfully pulled image .* in ({DURATION})", message
        ):
            return sum(
                float(amount) * SECONDS_PER_UNIT[unit]
                for amount, unit in re.findall(r"([\d.]+)(h|ms|µs|m|s)", found[1])
            )
    return None
