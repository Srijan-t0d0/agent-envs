"""Rewards come from saved evidence; an unknown state writes none."""

import json
from pathlib import Path
from typing import Any

from harness.desktop_files import Tree, tree_archive
from harness.desktop_tasks import FILE_TASKS, INVOICE
from harness.desktop_verify import verify_files


def attempt(path: Path, files: Tree, **receipt: Any) -> Path:
    (path / "attempt.json").write_text(
        json.dumps(
            {
                "writers_stopped": True,
                "final_state_captured": True,
                "cleanup": {"removal_verified": True},
            }
            | receipt
        )
    )
    (path / "final-file.tar").write_bytes(tree_archive(files))
    return path


def reward(path: Path) -> int | None:
    return verify_files(path, INVOICE.expected)[0]


def test_only_the_exact_files_earn_the_reward(tmp_path: Path) -> None:
    assert reward(attempt(tmp_path, INVOICE.expected)) == 1
    assert reward(attempt(tmp_path, INVOICE.start)) == 0


def test_leftover_containers_give_no_reward(tmp_path: Path) -> None:
    left = {"removal_verified": False}
    assert reward(attempt(tmp_path, INVOICE.expected, cleanup=left)) is None
    assert reward(attempt(tmp_path, INVOICE.expected, cleanup=None)) is None


def test_unknown_state_has_no_reward(tmp_path: Path) -> None:
    assert reward(attempt(tmp_path, INVOICE.expected, writers_stopped=False)) is None


def test_harbor_task_uses_the_same_instruction() -> None:
    tasks = Path(__file__).resolve().parents[3] / "tasks"
    text = (tasks / "desktop-file-invoice/instruction.md").read_text()
    assert text.strip() == FILE_TASKS["invoice"].instruction
