"""Adds up trials: status counts, recorded cost and the comparison groups."""

from collections import Counter
from collections.abc import Iterable
from statistics import median

from dashboard.models import (
    RecordedCost,
    ResultGroup,
    StatusCounts,
    TokenUsage,
    TrialStatus,
    TrialSummary,
)


def count_statuses(trials: Iterable[TrialSummary]) -> StatusCounts:
    trials_by_status = Counter(trial.status for trial in trials)
    passed = trials_by_status[TrialStatus.PASSED]
    failed = trials_by_status[TrialStatus.FAILED]
    return StatusCounts(
        trials=trials_by_status.total(),
        graded=passed + failed,
        passed=passed,
        failed=failed,
        no_result=trials_by_status[TrialStatus.NO_RESULT],
        running=trials_by_status[TrialStatus.RUNNING],
        cancelled=trials_by_status[TrialStatus.CANCELLED],
    )


def add_recorded_costs(trials: Iterable[TrialSummary]) -> RecordedCost:
    costs = [trial.cost_usd for trial in trials if trial.cost_usd is not None]
    return RecordedCost(
        total_usd=sum(costs) if costs else None, trials_with_cost=len(costs)
    )


def group_results(trials: Iterable[TrialSummary]) -> list[ResultGroup]:
    """One group per task, agent and model, in that order."""
    trials_by_key: dict[tuple[str, str, str], list[TrialSummary]] = {}
    for trial in trials:
        key = (trial.task, trial.agent, trial.model or "")
        trials_by_key.setdefault(key, []).append(trial)
    return [
        ResultGroup(
            task=task,
            agent=agent,
            model=model or None,
            counts=count_statuses(group_trials),
            cost=add_recorded_costs(group_trials),
            median_duration_seconds=_median(
                trial.duration_seconds for trial in group_trials
            ),
            median_turns=_median(trial.turns for trial in group_trials),
        )
        for (task, agent, model), group_trials in sorted(trials_by_key.items())
    ]


def _median(values: Iterable[float | None]) -> float | None:
    recorded = [value for value in values if value is not None]
    return median(recorded) if recorded else None


def add_tokens(usages: list[TokenUsage]) -> TokenUsage:
    return TokenUsage(
        input=sum(usage.input for usage in usages),
        cached=sum(usage.cached for usage in usages),
        output=sum(usage.output for usage in usages),
    )
