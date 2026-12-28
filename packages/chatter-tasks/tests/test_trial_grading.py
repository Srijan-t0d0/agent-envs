import json
from pathlib import Path

import pytest

from chatter_tasks.grading import grade_trial
from chatter_tasks.scenario import ACTOR, CHANNEL, TEXT, VERSION

BASELINE = {"version": VERSION, "tables": {}, "messages": [], "target_draft": None}
POSTED = {
    "channel_id": CHANNEL,
    "ts": 1,
    "user_id": ACTOR,
    "text": TEXT,
    "thread_ts": None,
    "subtype": None,
    "deleted": False,
}


def write(folder: Path, **files: object) -> Path:
    for name, value in files.items():
        (folder / f"{name.replace('_', '-')}.json").write_text(json.dumps(value))
    return folder


@pytest.mark.parametrize("messages,reward", [([POSTED], 1), ([], 0)])
def test_the_final_state_decides_the_reward(
    tmp_path: Path, messages: list[object], reward: int
) -> None:
    final = {**BASELINE, "messages": messages}
    evidence = write(tmp_path, baseline=BASELINE, final_state=final)
    assert grade_trial("post-v1", evidence)[0] == reward


def test_a_missing_final_state_gives_no_reward(tmp_path: Path) -> None:
    reward, reason = grade_trial("post-v1", write(tmp_path, baseline=BASELINE))
    assert reward is None
    assert "no final state" in reason


def test_crashed_tools_give_no_reward_even_when_the_state_is_right(
    tmp_path: Path,
) -> None:
    final = {**BASELINE, "messages": [POSTED]}
    evidence = write(
        tmp_path, baseline=BASELINE, final_state=final, crashed="mcp-server"
    )
    reward, reason = grade_trial("post-v1", evidence)
    assert reward is None
    assert "mcp-server crashed" in reason
