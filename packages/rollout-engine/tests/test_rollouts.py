import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from rollout_engine import rollouts
from rollout_engine.attempt import AttemptOptions
from rollout_engine.rollouts import read_rollout, run_rollouts
from rollout_engine.settings import AgentSettings

TASK = Path(__file__).resolve().parents[3] / "tasks" / "chatter-post"


def receipt(folder: Path, outcome: str, **fields: Any) -> dict[str, Any]:
    return {
        "attempt_id": "a" * 32,
        "task": "chatter-post",
        "agent": "tools",
        "primary": {"outcome": outcome},
        "cleanup": {"status": "complete"},
        "artifacts": str(folder),
        **fields,
    }


@pytest.mark.parametrize(
    ("outcome", "graded", "reward", "status"),
    [
        ("completed", 0.0, 0.0, "completed"),
        ("completed", None, None, "verification_error"),
        # The model server broke, so an untouched world says nothing about the agent.
        ("model_error", 0.0, None, "model_error"),
        ("execution_error", 0.0, None, "execution_error"),
    ],
)
def test_only_a_known_grade_is_a_reward(
    tmp_path: Path,
    outcome: str,
    graded: float | None,
    reward: float | None,
    status: str,
) -> None:
    rollout = read_rollout(receipt(tmp_path, outcome, reward=graded))
    assert rollout.reward == reward
    assert rollout.status == status
    assert (rollout.error is None) == (reward is not None)


def test_a_half_written_last_turn_is_left_out(tmp_path: Path) -> None:
    (tmp_path / "agent").mkdir()
    turn = json.dumps({"reply": {"content": "ok"}, "provider_call": None})
    (tmp_path / "agent" / "episode.jsonl").write_text(turn + "\n" + turn[:9])
    assert len(read_rollout(receipt(tmp_path, "execution_error")).turns) == 1


def test_cancelling_waits_until_every_world_is_removed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    started: list[Path] = []
    removed: list[Path] = []

    async def run_attempt(options: AttemptOptions) -> None:
        started.append(options.task)
        try:
            await asyncio.sleep(60)
        finally:
            await asyncio.sleep(0.05)
            removed.append(options.task)

    monkeypatch.setattr(rollouts, "run_attempt", run_attempt)

    async def cancel_while_running() -> None:
        agent = AgentSettings(kind="nothing")
        call = asyncio.create_task(
            run_rollouts([TASK], agent, root=tmp_path, repeats=3, max_running=2)
        )
        while len(started) < 2:
            await asyncio.sleep(0)
        call.cancel()
        with pytest.raises(asyncio.CancelledError):
            await call

    asyncio.run(cancel_while_running())
    assert len(removed) == len(started) == 2
