"""Finds a trial's trajectory and screenshots, wherever its agent saved them."""

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from dashboard.files import find_file_inside, list_subfolders, read_json_object
from dashboard.json_values import nested_value
from dashboard.models import TrialFile
from dashboard.trajectory import FindScreenshot, Trajectory, read_trajectory

TRAJECTORY_PATHS = (
    "agent/episode.jsonl",
    "agent/mcp/trajectory.jsonl",
    "agent/browser/trajectory.jsonl",
    "agent/desktop/trajectory.jsonl",
)
WORLD_PATH = "artifacts/evidence"


@dataclass
class Evidence:
    trajectory: Trajectory
    attempt_folder: Path | None  # what the run kept outside its trial folder
    trial_folder: Path

    @property
    def world_folder(self) -> Path | None:
        """Where the app's database was saved, before and after the run.

        Harbor copies it into the trial. Runs before 29 December 2026 kept it outside.
        """
        saved_by_harbor = self.trial_folder / WORLD_PATH
        if find_file_inside(self.trial_folder, f"{WORLD_PATH}/baseline.json"):
            return saved_by_harbor
        return self.attempt_folder


def read_evidence(trial_folder: Path, attempts_folders: list[Path]) -> Evidence:
    for trajectory_path in TRAJECTORY_PATHS:
        trajectory_file = find_file_inside(trial_folder, trajectory_path)
        if trajectory_file is None:
            continue
        find_beside_trajectory = _screenshot_finder(
            "trial", trial_folder, Path(trajectory_path).parent.as_posix()
        )
        trajectory = read_trajectory(trajectory_file, find_beside_trajectory)
        attempt_folder = _find_attempt_folder(
            trial_folder.name, trajectory.attempt_id, attempts_folders
        )
        screenshots_path = f"agent/{trajectory.attempt_id}"
        if attempt_folder and (attempt_folder / screenshots_path).is_dir():
            find_in_attempt = _screenshot_finder(
                "attempt", attempt_folder, screenshots_path
            )
            trajectory = read_trajectory(trajectory_file, find_in_attempt)
        return Evidence(trajectory, attempt_folder, trial_folder)
    return Evidence(
        Trajectory(),
        _find_attempt_folder(trial_folder.name, None, attempts_folders),
        trial_folder,
    )


def _find_attempt_folder(
    trial_name: str, attempt_id: str | None, attempts_folders: list[Path]
) -> Path | None:
    """The folder, outside the job, of the attempt that this trial's result is from.

    Harbor retries a trial that broke, so one trial can have several attempts. The
    right one holds the trajectory's attempt id. If that cannot settle it, say so
    with None: another attempt's screenshots or database would mislead.
    """
    candidates = [
        attempt_folder
        for attempts_folder in attempts_folders
        for attempt_folder in list_subfolders(attempts_folder)
        if _belongs_to_trial(attempt_folder, trial_name)
    ]
    for attempt_folder in candidates:
        if attempt_id and (attempt_folder / "agent" / attempt_id).is_dir():
            return attempt_folder
    return candidates[0] if len(candidates) == 1 else None


def _belongs_to_trial(attempt_folder: Path, trial_name: str) -> bool:
    """A desktop attempt names its trial in trial.json. A Chatter attempt's folder
    name is derived from the trial's name (evals/browser_agent.py, trial_attempt_id).
    """
    chatter_name = hashlib.sha256(f"chatter-attempt:{trial_name}".encode()).hexdigest()
    if attempt_folder.name == chatter_name[:32]:
        return True
    attempt_record = read_json_object(attempt_folder / "trial.json")
    return bool(nested_value(attempt_record, "trial") == trial_name)


def _screenshot_finder(
    folder_kind: Literal["trial", "attempt"], folder: Path, screenshots_path: str
) -> FindScreenshot:
    def find_screenshot(file_name: str) -> TrialFile | None:
        path = f"{screenshots_path}/{file_name}"
        if find_file_inside(folder, path) is None:
            return None
        return TrialFile(folder=folder_kind, path=path)

    return find_screenshot
