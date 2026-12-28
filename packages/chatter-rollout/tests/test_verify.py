"""The Harbor verifier grades saved snapshots; unknown states write no reward."""

import json
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from chatter.ui import create_ui_app
from chatter.world import drop_world, fresh_world
from chatter_rollout.scenario import snapshot
from chatter_rollout.verify import verify, verify_desktop
from harness.desktop_files import tree_archive
from harness.desktop_tasks import INVOICE

Attempt = Callable[..., Path]


@pytest.fixture
def attempt(tmp_path: Path) -> Attempt:
    """A dm-react attempt directory with a real baseline and final state."""
    url = fresh_world(prune_templates=False)
    try:
        (tmp_path / "baseline.json").write_text(json.dumps(snapshot(url), default=str))
        with TestClient(create_ui_app(url)) as client:
            assert client.post(
                "/api/reactions.add",
                headers={"Authorization": "Bearer xoxp-ana"},
                json={
                    "channel": "D0ANACHO",
                    "timestamp": "1793446500.000100",
                    "name": "white_check_mark",
                },
            ).json()["ok"]
        (tmp_path / "final-state.json").write_text(
            json.dumps(snapshot(url), default=str)
        )
    finally:
        drop_world(url)

    def receipt(**fields: Any) -> Path:
        (tmp_path / "attempt.json").write_text(
            json.dumps(
                {"scenario": "dm-react-v1", "cleanup": {"status": "complete"}} | fields
            )
        )
        return tmp_path

    return receipt


def test_a_broken_world_has_no_reward(attempt: Attempt) -> None:
    assert verify("dm-react-v1", attempt())[0] == 1
    assert verify("dm-react-v1", attempt(cleanup={"status": "failed"}))[0] is None
    assert verify("dm-react-v1", attempt(crashed_servers=["app"]))[0] is None


def test_cli_writes_reward_or_exits_1(attempt: Attempt, tmp_path: Path) -> None:
    path = attempt()
    reward = tmp_path / "reward.txt"
    command = [
        sys.executable,
        "-m",
        "chatter_rollout.verify",
        "--scenario",
        "dm-react-v1",
        "--attempt",
        str(path),
        "--reward",
        str(reward),
    ]
    assert subprocess.run(command, check=False).returncode == 0
    assert reward.read_text() == "1"
    reward.unlink()
    (path / "final-state.json").unlink()
    refused = subprocess.run(command, check=False, capture_output=True, text=True)
    assert refused.returncode == 1
    assert refused.stdout.startswith("not graded: ")
    assert not reward.exists()


def test_a_file_task_needs_right_files_too(tmp_path: Path) -> None:
    assert verify_desktop(tmp_path, "invoice")[0] is None  # no desktop was saved
    desktop = tmp_path / "agent" / "one"
    desktop.mkdir(parents=True)
    (desktop / "attempt.json").write_text(
        json.dumps(
            {
                "writers_stopped": True,
                "final_state_captured": True,
                "cleanup": {"removal_verified": True},
            }
        )
    )
    for files, reward in ((INVOICE.expected, 1), (INVOICE.start, 0)):
        (desktop / "final-file.tar").write_bytes(tree_archive(files))
        assert verify_desktop(tmp_path, "invoice")[0] == reward
