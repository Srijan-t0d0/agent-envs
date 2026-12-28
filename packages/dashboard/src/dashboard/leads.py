"""Lists what is worth a look in a run, with the steps where it happened."""

from dashboard.models import Lead, StepOutcome, TrialStatus
from dashboard.run_record import RunRecord


def find_leads(run: RunRecord) -> list[Lead]:
    leads = [
        Lead(
            title="Input with no visible effect",
            detail="The cause is often in the step just before.",
            steps=run.steps_without_effect,
        ),
        Lead(
            title="Replies the harness refused",
            detail="They broke the tool's rules, so the app never saw them.",
            steps=run.steps_that_ended(StepOutcome.REJECTED),
        ),
        Lead(
            title="Tool calls that failed",
            detail="The tool or the agent's code returned an error.",
            steps=run.steps_that_ended(StepOutcome.FAILED),
        ),
    ]
    found_leads = [lead for lead in leads if lead.steps]
    if run.unusual_changes and run.trial.status is TrialStatus.FAILED:
        found_leads.append(
            Lead(
                title="Unlike every passing run",
                detail=f"{'; '.join(run.unusual_changes)}.",
                steps=[],
            )
        )
    return found_leads
