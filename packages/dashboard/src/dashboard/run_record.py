"""Everything a diagnosis may use about one run, and the facts it rests on."""

from dataclasses import dataclass, field
from typing import Any

from dashboard.json_values import nested_value, readable_text, text_or_none
from dashboard.models import (
    GradeDifference,
    Step,
    StepOutcome,
    TrialDetail,
    WorldChange,
)

NOT_GRADED = "not graded:"  # how a verifier says the world was unusable
OUTAGE_ERROR = "gitea_unreachable"  # what our tools answer when the app is down


@dataclass(frozen=True)
class RunRecord:
    trial: TrialDetail
    steps: list[Step]
    agent_summary: dict[str, Any] | None = None
    script_log: str = ""  # what a scripted agent printed
    world_changes: list[WorldChange] | None = None
    unusual_changes: list[str] = field(default_factory=list)
    grade_differences: list[GradeDifference] = field(default_factory=list)

    @property
    def provider_error(self) -> str | None:
        if nested_value(self.agent_summary, "error", "phase") != "provider":
            return None
        error_type = text_or_none(nested_value(self.agent_summary, "error", "type"))
        return error_type or "error"

    @property
    def grader_refusal(self) -> str | None:
        """Why the grader would not grade: it found the world was unusable."""
        for line in (self.trial.verifier_output or "").splitlines():
            if line.startswith(NOT_GRADED):
                return line.removeprefix(NOT_GRADED).strip()
        return None

    @property
    def was_app_unreachable(self) -> bool:
        return OUTAGE_ERROR in self.script_log or any(
            OUTAGE_ERROR in readable_text(tool_call.result)
            for step in self.steps
            for tool_call in step.tool_calls
        )

    @property
    def steps_without_effect(self) -> list[int]:
        return [step.number for step in self.steps if step.had_no_effect]

    def steps_that_ended(self, outcome: StepOutcome) -> list[int]:
        return [step.number for step in self.steps if step.outcome is outcome]
