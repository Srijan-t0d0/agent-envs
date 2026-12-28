"""Checks that the parts around the agent worked, from what the run recorded."""

from dashboard.json_values import nested_value, text_or_none
from dashboard.models import CheckState, HealthCheck, StepOutcome, TrialStatus
from dashboard.run_record import RunRecord
from dashboard.screen_changes import was_effect_judged

# This many inputs without effect is more than a stray misclick.
UNRESPONSIVE_COUNT = 5
SLOW_REPLY_SECONDS = 30


def check_health(run: RunRecord) -> list[HealthCheck]:
    checks = [
        _check_start(run),
        _check_provider(run),
        _check_input(run),
        _check_cleanup(run),
        _check_grader(run),
    ]
    if run.was_app_unreachable:
        outage = HealthCheck(
            name="App stayed reachable",
            state=CheckState.PROBLEM,
            detail="A tool could not connect to it.",
        )
        checks.insert(1, outage)
    return checks


def _check_start(run: RunRecord) -> HealthCheck:
    name = "World started"
    if run.steps:
        return HealthCheck(
            name=name, state=CheckState.OK, detail="The agent took steps."
        )
    if run.trial.verifier_output is not None:
        return HealthCheck(
            name=name, state=CheckState.OK, detail="The run got as far as grading."
        )
    if run.trial.exception is not None:
        return HealthCheck(
            name=name,
            state=CheckState.PROBLEM,
            detail=f"{run.trial.exception.type} before any step.",
        )
    return HealthCheck(
        name=name, state=CheckState.NOT_RECORDED, detail="No steps were saved."
    )


def _check_provider(run: RunRecord) -> HealthCheck:
    name = "Model provider answered"
    if run.trial.script is not None:
        return HealthCheck(
            name=name,
            state=CheckState.NOT_RECORDED,
            detail="Scripted run: no model was called.",
        )
    error_type = run.provider_error
    if error_type is not None:
        return HealthCheck(
            name=name,
            state=CheckState.PROBLEM,
            detail=f"{error_type} at step {len(run.steps)}.",
        )
    timed_steps = [step for step in run.steps if step.provider_seconds is not None]
    if not timed_steps:
        return HealthCheck(
            name=name,
            state=CheckState.NOT_RECORDED,
            detail="No reply times were saved.",
        )
    slowest = max(timed_steps, key=lambda step: step.provider_seconds or 0)
    slowest_seconds = slowest.provider_seconds or 0
    return HealthCheck(
        name=name,
        state=CheckState.WARNING
        if slowest_seconds > SLOW_REPLY_SECONDS
        else CheckState.OK,
        detail=f"Slowest reply {slowest_seconds:.1f} s, at step {slowest.number}.",
    )


def _check_input(run: RunRecord) -> HealthCheck:
    """Judges only steps that were compared: other steps prove nothing either way."""
    name = "Input changed the screen"
    failed_count = len(run.steps_that_ended(StepOutcome.FAILED))
    if failed_count:
        return HealthCheck(
            name="Tool calls worked",
            state=CheckState.WARNING,
            detail=f"{failed_count} of {len(run.steps)} steps returned an error.",
        )
    if run.steps and not any(step.action for step in run.steps):
        return HealthCheck(
            name="Tool calls worked",
            state=CheckState.OK,
            detail="No step returned an error.",
        )
    judged_count = sum(was_effect_judged(step) for step in run.steps)
    if judged_count == 0:
        return HealthCheck(
            name=name,
            state=CheckState.NOT_RECORDED,
            detail="There are no screenshots to compare."
            if run.steps
            else "No steps were saved.",
        )
    unaffected_count = len(run.steps_without_effect)
    return HealthCheck(
        name=name,
        state=CheckState.WARNING
        if unaffected_count >= UNRESPONSIVE_COUNT
        else CheckState.OK,
        detail=f"{judged_count - unaffected_count} of {judged_count} inputs did.",
    )


def _check_cleanup(run: RunRecord) -> HealthCheck:
    name = "World closed cleanly"
    verifier_output = run.trial.verifier_output or ""
    cleanup_status = text_or_none(nested_value(run.agent_summary, "cleanup_status"))
    if "cleanup=complete" in verifier_output or cleanup_status == "removed":
        return HealthCheck(
            name=name, state=CheckState.OK, detail="Everything it started was removed."
        )
    if "cleanup=" in verifier_output or cleanup_status is not None:
        return HealthCheck(
            name=name,
            state=CheckState.PROBLEM,
            detail=f"Cleanup status: {cleanup_status or 'not complete'}.",
        )
    return HealthCheck(
        name=name, state=CheckState.NOT_RECORDED, detail="This run did not record it."
    )


def _check_grader(run: RunRecord) -> HealthCheck:
    name = "Grader finished"
    if run.trial.reward is not None:
        return HealthCheck(
            name=name, state=CheckState.OK, detail=f"Reward {run.trial.reward:g}."
        )
    if run.trial.status is TrialStatus.RUNNING:
        return HealthCheck(
            name=name, state=CheckState.NOT_RECORDED, detail="It has not graded yet."
        )
    refusal = run.grader_refusal
    if refusal is not None:
        detail = f"It refused to grade: {refusal}"
    elif run.trial.exception is not None:
        detail = f"{run.trial.exception.type}: no reward."
    else:
        detail = "No reward was recorded."
    return HealthCheck(name=name, state=CheckState.PROBLEM, detail=detail)
