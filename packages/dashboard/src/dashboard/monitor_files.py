"""Reads what the engine's monitor saves: samples, warnings and prices."""

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from dashboard.engine_job_models import MachineMeasure
from dashboard.files import read_json_lines, read_json_object
from dashboard.json_values import (
    nested_value,
    number_or_none,
    text_or_none,
    time_or_none,
)

SIZE_NAMES = {
    MachineMeasure.CPU: "cpu_total_cores",
    MachineMeasure.MEMORY: "memory_total_bytes",
    MachineMeasure.DISK_USED: "disk_total_bytes",
}


@dataclass(frozen=True)
class ComputerReading:
    name: str
    type: str | None
    values: dict[MachineMeasure, float | None]
    sizes: dict[MachineMeasure, float | None]


@dataclass(frozen=True)
class MonitorSample:
    at: datetime
    machines: list[ComputerReading] | None  # null if they could not be read
    engine_host: ComputerReading | None
    pods_running: float | None
    pods_pending: float | None


@dataclass(frozen=True)
class KubernetesWarning:
    at: datetime
    attempt_id: str | None
    object: str
    reason: str
    message: str
    count: int


@dataclass(frozen=True)
class Prices:
    machine_usd_per_hour: float
    cluster_usd_per_hour: float


@dataclass(frozen=True)
class MonitorFiles:
    samples: list[MonitorSample]
    warnings: list[KubernetesWarning] | None  # null if they were not recorded
    prices: Prices | None


def read_monitor_files(root: Path) -> MonitorFiles:
    folder = root / "monitor"
    return MonitorFiles(
        samples=_read_samples(folder / "samples.jsonl"),
        warnings=_read_warnings(folder / "warnings.jsonl"),
        prices=_read_prices(folder / "prices.json"),
    )


def _read_samples(file: Path) -> list[MonitorSample]:
    samples = []
    for line in read_json_lines(file):
        at = time_or_none(line.get("at"))
        if at is None:
            continue
        machines, host = line.get("machines"), line.get("engine_host")
        samples.append(
            MonitorSample(
                at=at,
                machines=[
                    _parse_computer(machine, str(machine.get("name")))
                    for machine in machines
                    if isinstance(machine, dict)
                ]
                if isinstance(machines, list)
                else None,
                engine_host=_parse_computer(host, "engine")
                if isinstance(host, dict)
                else None,
                pods_running=number_or_none(nested_value(line, "pods", "running")),
                pods_pending=number_or_none(nested_value(line, "pods", "pending")),
            )
        )
    return samples


def _parse_computer(computer: dict[str, Any], name: str) -> ComputerReading:
    return ComputerReading(
        name=name,
        type=text_or_none(computer.get("type")),
        values={
            measure: number_or_none(computer.get(measure)) for measure in MachineMeasure
        },
        sizes={
            measure: number_or_none(computer.get(name))
            for measure, name in SIZE_NAMES.items()
        },
    )


def _read_warnings(file: Path) -> list[KubernetesWarning] | None:
    """The engine writes a warning again when its count grows; the last line counts."""
    if not file.is_file():
        return None
    latest: dict[tuple[str | None, str, str, str], KubernetesWarning] = {}
    for line in read_json_lines(file):
        at = time_or_none(line.get("at"))
        if at is None:
            continue
        warning = KubernetesWarning(
            at=at,
            attempt_id=text_or_none(line.get("attempt_id")),
            object=str(line.get("object")),
            reason=str(line.get("reason")),
            message=text_or_none(line.get("message")) or "",
            count=int(number_or_none(line.get("count")) or 1),
        )
        key = (warning.attempt_id, warning.object, warning.reason, warning.message)
        latest[key] = warning
    return list(latest.values())


def _read_prices(file: Path) -> Prices | None:
    prices = read_json_object(file)
    machine = number_or_none(nested_value(prices, "machine_usd_per_hour"))
    cluster = number_or_none(nested_value(prices, "cluster_usd_per_hour"))
    return (
        Prices(machine, cluster)
        if machine is not None and cluster is not None
        else None
    )
