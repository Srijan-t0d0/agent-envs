"""Works out where to look first when a run went wrong.

Every rule rests on something the run recorded, and the answer lists that evidence.
It cannot prove that the agent was at fault: a confusing or broken app can make a
capable agent fail. So when input kept having no effect, it says "unclear".
"""

from dashboard.health_checks import UNRESPONSIVE_COUNT, check_health
from dashboard.leads import find_leads
from dashboard.models import Diagnosis, Suspect, TrialStatus
from dashboard.run_record import RunRecord

STEP_LIMIT_STOPS = {"action_limit", "decision_limit", "max_turns"}


def diagnose(run: RunRecord) -> Diagnosis:
    suspect, headline, explanation = _choose_suspect(run)
    return Diagnosis(
        suspect=suspect,
        headline=headline,
        explanation=explanation,
        checks=check_health(run),
        leads=find_leads(run),
        world_changes=run.world_changes,
        grade_differences=run.grade_differences,
        grade_gap=_find_grade_gap(run),
    )


def _choose_suspect(run: RunRecord) -> tuple[Suspect, str, str]:
    match run.trial.status:
        case TrialStatus.RUNNING:
            return Suspect.NONE, "Still running", "There is nothing to diagnose yet."
        case TrialStatus.CANCELLED:
            return Suspect.NONE, "Cancelled", "Somebody stopped this run."
        case TrialStatus.PASSED if run.trial.was_expected is False:
            return (
                Suspect.ENVIRONMENT,
                "A script that should fail passed",
                "The grader accepted wrong work, so do not trust its other passes.",
            )
        case TrialStatus.PASSED:
            explanation = "The final state is what the task asked for."
            return Suspect.NONE, "Passed", explanation
        case TrialStatus.NO_RESULT:
            return _explain_missing_result(run)
        case TrialStatus.FAILED:
            return _explain_failure(run)


def _explain_missing_result(run: RunRecord) -> tuple[Suspect, str, str]:
    if run.provider_error is not None:
        return (
            Suspect.MODEL_PROVIDER,
            "The model provider failed",
            "The run ended on a failed model request."
            + " It says nothing about the agent or the app.",
        )
    if run.grader_refusal is not None:
        headline = "The environment failed during the run"
        return Suspect.ENVIRONMENT, headline, run.grader_refusal
    grader_lines = (run.trial.verifier_output or "").strip().splitlines()
    if grader_lines:
        return (
            Suspect.ENVIRONMENT,
            "The grader ended without a reward",
            f"Its last line was: {grader_lines[-1]}",
        )
    return (
        Suspect.ENVIRONMENT,
        "The run broke before it could be graded",
        "No reward was given, so do not count this against the agent.",
    )


def _explain_failure(run: RunRecord) -> tuple[Suspect, str, str]:
    if run.was_app_unreachable:
        return (
            Suspect.ENVIRONMENT,
            "The app was unreachable during the run",
            "It was graded anyway, so do not trust this reward.",
        )
    if run.trial.script is not None and run.trial.was_expected is False:
        return (
            Suspect.ENVIRONMENT,
            "A script that should pass failed",
            "No model took part, so the task, the app or the grader is wrong.",
        )
    if run.trial.script is not None:
        return (
            Suspect.NONE,
            "A scripted check failed its grade",
            "No model took part. A check that is meant to fail should end like this.",
        )
    if len(run.steps_without_effect) >= UNRESPONSIVE_COUNT:
        return (
            Suspect.UNCLEAR,
            "Repeated input changed nothing",
            "The target may be blank, disabled or already in use, or the app may have"
            + " ignored the input. The screenshots of those steps can tell.",
        )
    if not run.steps:
        return (
            Suspect.UNCLEAR,
            "Failed, with no steps saved",
            "Only the grade and the files below show what happened.",
        )
    if run.trial.stop_reason in STEP_LIMIT_STOPS:
        return (
            Suspect.AGENT,
            "The agent ran out of steps",
            "Nothing recorded points to the environment. Look for where it lost time.",
        )
    return (
        Suspect.AGENT,
        "The agent finished, but the result is wrong",
        "Nothing recorded points to the environment."
        + " Compare what it changed with what the task asked for.",
    )


def _find_grade_gap(run: RunRecord) -> str | None:
    """What the grader left unsaid, so a short list of faults is not read as complete.

    The desktop grader prints files=True or files=False. When the task also has a
    Chatter half, that half is only part of the overall grade.
    """
    if run.trial.status is not TrialStatus.FAILED:
        return None
    if run.world_changes is not None:
        output = run.trial.verifier_output or ""
        if "files=True" in output:
            return (
                "The files are correct, so the Chatter half failed."
                " The grader did not record why."
            )
        if "files=False" in output:
            return "The grader did not say whether the Chatter half passed too."
    if not run.grade_differences:
        return "The grader did not record which rule failed."
    return None
