"""Finds which services and attempts of a job used the network most."""

from collections import defaultdict

from dashboard.engine_job_models import AttemptTraffic, JobNetwork, ServiceTraffic
from dashboard.models import NetworkUse, ServiceNetworkUse
from dashboard.network_use import add_known

BUSIEST_SHOWN = 5


def summarize_network(
    network_by_attempt: dict[str, NetworkUse | None],
) -> JobNetwork | None:
    """None if no attempt saved its counters. The busiest come first."""
    measured = {ident: use for ident, use in network_by_attempt.items() if use}
    if not measured:
        return None
    uses_by_service: dict[str, list[ServiceNetworkUse]] = defaultdict(list)
    for use in measured.values():
        for service_use in use.services:
            uses_by_service[service_use.service].append(service_use)
    services = [
        ServiceTraffic(
            service=service,
            received_bytes=add_known([use.received_bytes for use in uses]),
            sent_bytes=add_known([use.sent_bytes for use in uses]),
        )
        for service, uses in uses_by_service.items()
    ]
    attempts = [
        AttemptTraffic(
            attempt_id=attempt_id,
            received_bytes=add_known([each.received_bytes for each in use.services]),
            sent_bytes=add_known([each.sent_bytes for each in use.services]),
        )
        for attempt_id, use in measured.items()
    ]
    return JobNetwork(
        measured_attempts=len(measured),
        services=sorted(services, key=_add_directions, reverse=True),
        busiest_attempts=sorted(attempts, key=_add_directions, reverse=True)[
            :BUSIEST_SHOWN
        ],
    )


def _add_directions(traffic: ServiceTraffic | AttemptTraffic) -> float:
    return (traffic.received_bytes or 0) + (traffic.sent_bytes or 0)
