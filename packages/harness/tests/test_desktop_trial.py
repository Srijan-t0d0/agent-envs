"""Finishing a desktop: everything must have stopped before the files are saved."""

from pathlib import Path

import pytest

from harness import desktop_trial


def finish_with(
    monkeypatch: pytest.MonkeyPatch, folder: Path, looks: list[list[int]]
) -> None:
    def refuse(pid: int, signum: int) -> None:
        raise PermissionError

    monkeypatch.setattr(desktop_trial, "EVIDENCE", folder)
    monkeypatch.setattr(desktop_trial, "FINISHING", folder / "finishing")
    monkeypatch.setattr(desktop_trial, "READ_TREE", "print('files')")
    monkeypatch.setattr(
        desktop_trial, "_others", lambda: looks.pop(0) if len(looks) > 1 else looks[0]
    )
    monkeypatch.setattr("os.kill", refuse)
    desktop_trial.finish(seconds=0.2)


def test_a_starting_health_check_does_not_lose_the_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    finish_with(monkeypatch, tmp_path, [[41], []])
    assert (tmp_path / "workspace.tar").read_text() == "files\n"


def test_no_files_are_saved_while_something_still_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(SystemExit, match="did not stop"):
        finish_with(monkeypatch, tmp_path, [[41]])
    assert not (tmp_path / "workspace.tar").exists()
