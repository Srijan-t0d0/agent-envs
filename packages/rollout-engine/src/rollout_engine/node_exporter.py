"""How much a machine's network and disks do, from two readings of node-exporter.

infra/node-exporter.yaml chooses the network cards and disks that it counts.
"""

import re
from dataclasses import dataclass

# The value of every counter, by its name and then by its labels, such as device="eth0".
Metrics = dict[str, dict[str, float]]

METRIC = re.compile(r"^(\w+)(?:\{(.*)\})? (\S+)$", re.MULTILINE)
# Over a shorter time a rate is mostly chance.
SHORTEST_SECONDS = 1


@dataclass(frozen=True, kw_only=True)
class MachineLoad:
    """What is not known is None."""

    network_received_bytes_per_second: float | None = None
    network_sent_bytes_per_second: float | None = None
    disk_read_bytes_per_second: float | None = None
    disk_written_bytes_per_second: float | None = None
    # Of the root filesystem.
    disk_used_bytes: int | None = None
    disk_total_bytes: int | None = None
    # The share of the time, from 0 to 1, in which something had to wait for it.
    cpu_waiting_share: float | None = None
    memory_waiting_share: float | None = None
    disk_waiting_share: float | None = None


class LoadMeter:
    """Remembers one machine's last reading, because most metrics only count up."""

    def __init__(self) -> None:
        self.last_metrics: Metrics = {}
        self.last_read_at = float("-inf")

    def measure(self, text: str, read_at: float) -> MachineLoad:
        """Takes node-exporter's text and when it was read, in seconds on any clock."""
        metrics = parse_metrics(text)
        seconds = read_at - self.last_read_at
        before = self.last_metrics if seconds >= SHORTEST_SECONDS else {}

        def rate(name: str) -> float | None:
            growth = sum_growth(before.get(name, {}), metrics.get(name, {}))
            return None if growth is None else growth / seconds

        def share(name: str) -> float | None:
            seconds_waited = rate(name)
            return None if seconds_waited is None else min(seconds_waited, 1)

        size = sum_all(metrics, "node_filesystem_size_bytes")
        free = sum_all(metrics, "node_filesystem_free_bytes")
        load = MachineLoad(
            network_received_bytes_per_second=rate("node_network_receive_bytes_total"),
            network_sent_bytes_per_second=rate("node_network_transmit_bytes_total"),
            disk_read_bytes_per_second=rate("node_disk_read_bytes_total"),
            disk_written_bytes_per_second=rate("node_disk_written_bytes_total"),
            disk_used_bytes=None if size is None or free is None else int(size - free),
            disk_total_bytes=None if size is None else int(size),
            cpu_waiting_share=share("node_pressure_cpu_waiting_seconds_total"),
            memory_waiting_share=share("node_pressure_memory_waiting_seconds_total"),
            disk_waiting_share=share("node_pressure_io_waiting_seconds_total"),
        )
        if seconds >= SHORTEST_SECONDS:
            self.last_metrics, self.last_read_at = metrics, read_at
        return load


def parse_metrics(text: str) -> Metrics:
    metrics: Metrics = {}
    for name, labels, value in METRIC.findall(text):
        metrics.setdefault(name, {})[labels] = float(value)
    return metrics


def sum_growth(before: dict[str, float], now: dict[str, float]) -> float | None:
    """None if a counter started again. A new network card counts from its second reading."""
    growths = [now[labels] - before[labels] for labels in now.keys() & before.keys()]
    return sum(growths) if growths and min(growths) >= 0 else None


def sum_all(metrics: Metrics, name: str) -> float | None:
    return sum(metrics[name].values()) if name in metrics else None
