"""Scripted runs check a task without a model. Each is meant to pass or to fail."""

from dashboard.models import TrialStatus


def is_meant_to_pass(script: str) -> bool | None:
    """None when the script's name does not say. Ours live in evals/good or evals/bad."""
    if script == "oracle" or script.startswith("good/"):
        return True
    if script == "nop" or script.startswith("bad/"):
        return False
    return None


def ended_as_expected(script: str | None, status: TrialStatus) -> bool | None:
    """None without a grade: a check that broke says nothing about the task."""
    should_pass = None if script is None else is_meant_to_pass(script)
    if should_pass is None or status not in {TrialStatus.PASSED, TrialStatus.FAILED}:
        return None
    return status is (TrialStatus.PASSED if should_pass else TrialStatus.FAILED)
