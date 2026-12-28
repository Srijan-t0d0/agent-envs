"""The durable record of one attempt, attempt.json, and the states it moves through."""

from enum import StrEnum
from pathlib import Path
from typing import Any

from harness.evidence import save

Message = dict[str, Any]


class State(StrEnum):
    SETUP = "setup"
    EXECUTION = "execution"
    VERIFICATION = "verification"
    TERMINAL = "terminal"


# A failed setup goes straight to verification: every attempt is cleaned up.
NEXT_STATES = {
    State.SETUP: {State.EXECUTION, State.VERIFICATION},
    State.EXECUTION: {State.VERIFICATION},
    State.VERIFICATION: {State.TERMINAL},
    State.TERMINAL: set[State](),
}


class Receipt:
    """What the attempt owns and what happened to it, saved as it happens.

    A name is saved before the thing it names is created, so that recovery can
    find whatever a killed supervisor left behind.
    """

    def __init__(self, path: Path, fields: Message) -> None:
        self.path = path
        self.fields: Message = {"state": State.SETUP, **fields}

    def __getitem__(self, name: str) -> Any:
        return self.fields[name]

    def __setitem__(self, name: str, value: Any) -> None:
        self.fields[name] = value

    @property
    def state(self) -> State:
        return State(self.fields["state"])

    def move_to(self, state: State) -> None:
        if state not in NEXT_STATES[self.state]:
            raise RuntimeError(f"An attempt cannot go from {self.state} to {state}")
        self.fields["state"] = state

    def save(self) -> None:
        save(self.path, self.fields)

    def try_save(self) -> None:
        """Save during cleanup, which must go on even when the disk fails."""
        try:
            self.save()
        except OSError as error:
            self.add_evidence_errors(type(error).__name__)

    def add_evidence_errors(self, *errors: Any) -> None:
        self.fields.setdefault("evidence_errors", []).extend(errors)

    def add_cleanup_error(self, resource: str, kind: str, **details: str) -> None:
        self.fields["cleanup"]["errors"].append(
            {"resource": resource, "type": kind, **details}
        )
