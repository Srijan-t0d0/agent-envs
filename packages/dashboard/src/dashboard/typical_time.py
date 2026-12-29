"""Describes many durations by their median and how long the slow ones take."""

from statistics import median, quantiles

from dashboard.engine_job_models import TypicalTime

FEWEST_FOR_PERCENTILE = 10


def describe_typical_time(seconds: list[float]) -> TypicalTime:
    """With few values, a percentile would mean nothing, so it gives the slowest."""
    has_enough = len(seconds) >= FEWEST_FOR_PERCENTILE
    return TypicalTime(
        median_seconds=median(seconds),
        slow_seconds=quantiles(seconds, n=10, method="inclusive")[-1]
        if has_enough
        else max(seconds),
        is_percentile=has_enough,
    )
