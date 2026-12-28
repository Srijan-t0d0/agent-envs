"""Groups rollouts by environment and task, across every job they ran in."""

from collections import defaultdict
from datetime import UTC, datetime

from dashboard.models import (
    CheckCounts,
    EnvironmentSummary,
    Rollout,
    TaskDetail,
    TaskSummary,
)
from dashboard.totals import add_recorded_costs, count_statuses, group_results

NO_ENVIRONMENT = "other"
LONG_AGO = datetime.min.replace(tzinfo=UTC)


def summarize_environments(rollouts: list[Rollout]) -> list[EnvironmentSummary]:
    """Every environment that has rollouts, with its tasks, both by name."""
    tasks_by_environment: dict[str, list[TaskSummary]] = defaultdict(list)
    for (environment, _), task in sorted(describe_tasks(rollouts).items()):
        summary = TaskSummary.model_validate(task.model_dump())
        tasks_by_environment[environment].append(summary)
    return [
        EnvironmentSummary(name=environment, tasks=tasks)
        for environment, tasks in tasks_by_environment.items()
    ]


def describe_tasks(rollouts: list[Rollout]) -> dict[tuple[str, str], TaskDetail]:
    """Each task with its rollouts, by environment and task name."""
    full_names = {rollout.task for rollout in rollouts if "/" in rollout.task}
    rollouts_by_task: dict[tuple[str, str], list[Rollout]] = defaultdict(list)
    for rollout in rollouts:
        rollouts_by_task[_split_task_name(rollout.task, full_names)].append(rollout)
    return {
        (environment, name): _describe_task(environment, name, task_rollouts)
        for (environment, name), task_rollouts in rollouts_by_task.items()
    }


def _split_task_name(task: str, full_names: set[str]) -> tuple[str, str]:
    """Harbor names tasks "environment/task".

    An unfinished rollout only has its folder's name, "environment-task", so look
    for a finished one that shows where to split it.
    """
    if "/" not in task:
        matches = [name for name in full_names if name.replace("/", "-") == task]
        if not matches:
            return NO_ENVIRONMENT, task
        task = matches[0]
    environment, _, name = task.partition("/")
    return environment, name


def _describe_task(environment: str, name: str, rollouts: list[Rollout]) -> TaskDetail:
    newest_first = sorted(
        rollouts, key=lambda rollout: rollout.started_at or LONG_AGO, reverse=True
    )
    by_model = [rollout for rollout in newest_first if rollout.script is None]
    by_script = [rollout for rollout in newest_first if rollout.script is not None]
    verdicts = _latest_verdicts(by_script)
    return TaskDetail(
        environment=environment,
        name=name,
        counts=count_statuses(by_model),
        checks=CheckCounts(checks=len(verdicts), as_expected=sum(verdicts)),
        models=sorted({rollout.model for rollout in by_model if rollout.model}),
        cost=add_recorded_costs(by_model),
        last_started_at=newest_first[0].started_at,
        groups=group_results(by_model),
        rollouts=by_model,
        check_rollouts=by_script,
    )


def _latest_verdicts(newest_first: list[Rollout]) -> list[bool]:
    """Whether each script ended as it should, the last time it was graded.

    Older runs may have met a grader that has been fixed since.
    """
    verdicts: dict[tuple[str, str | None], bool] = {}
    for rollout in newest_first:
        if rollout.was_expected is not None:
            verdicts.setdefault((rollout.agent, rollout.script), rollout.was_expected)
    return list(verdicts.values())
