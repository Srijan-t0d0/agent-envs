"""Decides what state a job is in and how each trial ended."""

from collections.abc import Callable
from typing import Any

from dashboard.json_values import nested_value, number_or_none, text_or_none
from dashboard.models import JobState, TrialStatus

FULL_REWARD = 1.0

# Harbor leaves finished_at empty both while a job runs and after it is killed.
# A quiet hour is longer than any trial here may take, so it means stopped.
STOPPED_AFTER_QUIET_SECONDS = 3600


def classify_job(
    job_result: dict[str, Any] | None, measure_quiet_seconds: Callable[[], float]
) -> JobState:
    """Measures the quiet time only if needed: that looks at every file in the job."""
    if text_or_none(nested_value(job_result, "finished_at")) is not None:
        return JobState.FINISHED
    if measure_quiet_seconds() > STOPPED_AFTER_QUIET_SECONDS:
        return JobState.STOPPED
    return JobState.RUNNING


def classify_trial(
    trial_result: dict[str, Any] | None, job_state: JobState
) -> tuple[TrialStatus, str | None]:
    """A trial's status, and the reason when there is no result.

    Only a reward makes a trial passed or failed. One that ended any other way
    says nothing about the agent, so it is not counted as a zero.
    """
    reward = number_or_none(
        nested_value(trial_result, "verifier_result", "rewards", "reward")
    )
    if reward is not None:
        passed = reward >= FULL_REWARD
        return (TrialStatus.PASSED if passed else TrialStatus.FAILED), None
    exception_type = text_or_none(
        nested_value(trial_result, "exception_info", "exception_type")
    )
    if exception_type == "CancelledError":
        return TrialStatus.CANCELLED, None
    if exception_type is not None:
        return TrialStatus.NO_RESULT, exception_type
    if text_or_none(nested_value(trial_result, "finished_at")) is not None:
        return TrialStatus.NO_RESULT, "Finished without a reward"
    if job_state is JobState.RUNNING:
        return TrialStatus.RUNNING, None
    return TrialStatus.NO_RESULT, "The job ended before this trial did"
