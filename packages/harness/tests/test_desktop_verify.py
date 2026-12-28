"""Rewards come from saved files; an unknown state writes none."""

from pathlib import Path

from harness.desktop_files import tree_archive
from harness.desktop_tasks import FILE_TASKS, INVOICE
from harness.desktop_verify import verify_files


def test_only_the_exact_files_earn_the_reward(tmp_path: Path) -> None:
    for files, reward in ((INVOICE.expected, 1), (INVOICE.start, 0)):
        (tmp_path / "workspace.tar").write_bytes(tree_archive(files))
        assert verify_files(tmp_path, INVOICE.expected)[0] == reward


def test_unknown_state_has_no_reward(tmp_path: Path) -> None:
    assert verify_files(tmp_path, INVOICE.expected)[0] is None


def test_harbor_task_uses_the_same_instruction() -> None:
    tasks = Path(__file__).resolve().parents[3] / "tasks"
    text = (tasks / "desktop-file-invoice/instruction.md").read_text()
    assert text.strip() == FILE_TASKS["invoice"].instruction
