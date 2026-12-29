"""Turns a run's network counters into what each service received and sent."""

from datetime import datetime
from pathlib import Path
from typing import Any

from dashboard.files import read_json_lines
from dashboard.json_values import nested_value, number_or_none, time_or_none
from dashboard.models import NetworkUse, ServiceNetworkUse

# One counter's readings, with None where it was not read.
Counts = list[float | None]


def read_network_use(path: Path) -> NetworkUse | None:
    return measure_network(read_json_lines(path))


def measure_network(lines: list[dict[str, Any]]) -> NetworkUse | None:
    """Takes the lines of resources.jsonl. None if no line has a counter."""
    samples = [
        (at, line["network"])
        for line in lines
        if (at := time_or_none(line.get("at")))
        and isinstance(line.get("network"), dict)
    ]
    services = {service for _, network in samples for service in network}
    if not services:
        return None
    moments = [at for at, _ in samples]

    def read_counts(service: str, name: str) -> Counts:
        return [
            number_or_none(nested_value(network, service, name))
            for _, network in samples
        ]

    return NetworkUse(
        seconds=[(at - moments[0]).total_seconds() for at in moments],
        services=[
            _describe_service(
                service,
                moments,
                received=read_counts(service, "received_bytes"),
                sent=read_counts(service, "sent_bytes"),
            )
            for service in sorted(services)
        ],
    )


def _describe_service(
    service: str, moments: list[datetime], received: Counts, sent: Counts
) -> ServiceNetworkUse:
    received_growth, sent_growth = _find_growth(received), _find_growth(sent)
    return ServiceNetworkUse(
        service=service,
        received_bytes=add_known(received_growth),
        sent_bytes=add_known(sent_growth),
        received_bytes_per_second=_find_rates(received_growth, moments),
        sent_bytes_per_second=_find_rates(sent_growth, moments),
    )


def _find_growth(counts: Counts) -> Counts:
    """How much was added at each reading. A pod that restarts counts from 0 again."""
    growth: Counts = []
    latest = 0.0
    for count in counts:
        if count is None:
            growth.append(None)
            continue
        growth.append(count - latest if count >= latest else count)
        latest = count
    return growth


def add_known(amounts: Counts) -> float | None:
    """None, not 0, if every amount is unknown."""
    known = [amount for amount in amounts if amount is not None]
    return sum(known) if known else None


def _find_rates(growth: Counts, moments: list[datetime]) -> Counts:
    """The first reading has no rate, since nobody knows how long its bytes took."""
    rates: Counts = [None]
    for index in range(1, len(growth)):
        added = growth[index]
        seconds = (moments[index] - moments[index - 1]).total_seconds()
        rates.append(None if added is None or seconds <= 0 else added / seconds)
    return rates
