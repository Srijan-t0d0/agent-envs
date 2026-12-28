from pathlib import Path

import pytest

from chatter_rollout.receipt import Receipt, State


def receipt_in(path: Path, *states: State) -> Receipt:
    receipt = Receipt(path / "attempt.json", {"cleanup": {"errors": []}})
    for state in states:
        receipt.move_to(state)
    return receipt


def test_a_failed_setup_skips_the_agent_but_not_the_cleanup(tmp_path: Path) -> None:
    receipt = receipt_in(tmp_path, State.VERIFICATION, State.TERMINAL)
    assert receipt.state is State.TERMINAL


@pytest.mark.parametrize(
    ("path", "wrong"),
    [
        ([], State.TERMINAL),
        ([State.EXECUTION], State.TERMINAL),
        ([State.EXECUTION, State.VERIFICATION], State.EXECUTION),
        ([State.VERIFICATION, State.TERMINAL], State.SETUP),
    ],
)
def test_an_attempt_cannot_skip_cleanup_or_go_back(
    tmp_path: Path, path: list[State], wrong: State
) -> None:
    receipt = receipt_in(tmp_path, *path)
    before = receipt.state
    with pytest.raises(RuntimeError, match="cannot go from"):
        receipt.move_to(wrong)
    assert receipt.state is before


def test_cleanup_goes_on_when_the_receipt_cannot_be_saved(tmp_path: Path) -> None:
    receipt = receipt_in(tmp_path / "missing")
    receipt.try_save()
    assert receipt["evidence_errors"] == ["FileNotFoundError"]
