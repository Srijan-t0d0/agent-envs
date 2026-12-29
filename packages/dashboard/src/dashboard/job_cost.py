"""Estimates what a job's machines and cluster cost, from the monitor's samples."""

from itertools import pairwise

from dashboard.engine_job_models import JobCost
from dashboard.machine_report import LONGEST_SAMPLE_GAP
from dashboard.monitor_files import MonitorSample, Prices


def estimate_cost(
    samples: list[MonitorSample],
    prices: Prices | None,
    graded: int,
    is_shared: bool,
) -> JobCost | None:
    """None without prices, or if the machines were never measured."""
    if prices is None:
        return None
    measured_seconds = machine_seconds = 0.0
    for sample, following in pairwise(samples):
        gap = following.at - sample.at
        if sample.machines is None or gap > LONGEST_SAMPLE_GAP:
            continue
        measured_seconds += gap.total_seconds()
        machine_seconds += gap.total_seconds() * len(sample.machines)
    if not measured_seconds:
        return None
    machine_hours = machine_seconds / 3600
    estimated_usd = (
        machine_hours * prices.machine_usd_per_hour
        + measured_seconds / 3600 * prices.cluster_usd_per_hour
    )
    return JobCost(
        estimated_usd=estimated_usd,
        usd_per_graded_attempt=estimated_usd / graded if graded else None,
        machine_hours=machine_hours,
        measured_seconds=measured_seconds,
        is_shared=is_shared,
    )
