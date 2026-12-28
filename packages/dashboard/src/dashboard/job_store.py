"""Finds jobs and trials in the folders the server was given, and reads them."""

import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from dashboard.diagnosis import diagnose
from dashboard.environments import describe_tasks, summarize_environments
from dashboard.evidence import Evidence, read_evidence
from dashboard.files import (
    find_file_inside,
    last_write_time,
    list_subfolders,
    read_json_object,
)
from dashboard.grade_differences import read_agent_summary, read_grade_differences
from dashboard.json_values import nested_value, number_or_none, time_or_none
from dashboard.live import describe_live_rollout
from dashboard.models import (
    Diagnosis,
    EnvironmentSummary,
    JobDetail,
    JobState,
    JobSummary,
    LiveRollout,
    Performance,
    Rollout,
    Step,
    StepPage,
    TaskDetail,
    TrialDetail,
    TrialFile,
    TrialStatus,
    TrialSummary,
    WorldChange,
)
from dashboard.performance import read_performance
from dashboard.run_record import RunRecord
from dashboard.screen_changes import add_screen_changes
from dashboard.status import classify_job
from dashboard.totals import add_recorded_costs, count_statuses, group_results
from dashboard.trial_reader import (
    read_script_log,
    read_trial_detail,
    read_trial_summary,
)
from dashboard.world_changes import (
    describe_unusual_changes,
    mark_seen_in_passing_runs,
    read_world_changes,
)


class NotFoundError(Exception):
    pass


class JobStore:
    """Reads from disk on every call; the files are the only state.

    jobs_folders hold Harbor job folders. attempts_folders hold what agents keep
    outside the job folder, such as the desktop agent's screenshots.
    """

    def __init__(
        self, jobs_folders: list[Path], attempts_folders: list[Path] | None = None
    ) -> None:
        self.jobs_folders = [folder.resolve() for folder in jobs_folders]
        self.attempts_folders = [folder.resolve() for folder in attempts_folders or []]

    def list_jobs(self) -> list[JobSummary]:
        """All jobs, newest first."""
        jobs = self._read_all_jobs()
        long_ago = datetime.min.replace(tzinfo=UTC)
        jobs.sort(key=lambda job: job.started_at or long_ago, reverse=True)
        return [JobSummary.model_validate(job.model_dump()) for job in jobs]

    def list_environments(self) -> list[EnvironmentSummary]:
        return summarize_environments(self._read_all_rollouts())

    def read_task(self, environment: str, task_name: str) -> TaskDetail:
        task = describe_tasks(self._read_all_rollouts()).get((environment, task_name))
        if task is None:
            raise NotFoundError("No such task")
        return task

    def read_job(self, job_id: str) -> JobDetail:
        return _read_job_folder(job_id, self._find_job_folder(job_id))

    def read_trial(self, job_id: str, trial_name: str) -> TrialDetail:
        trial_folder = self._find_trial_folder(job_id, trial_name)
        return read_trial_detail(
            trial_folder,
            job_id,
            _read_job_state(trial_folder.parent),
            read_evidence(trial_folder, self.attempts_folders),
        )

    def read_steps(
        self, job_id: str, trial_name: str, offset: int, limit: int
    ) -> StepPage:
        trial_folder = self._find_trial_folder(job_id, trial_name)
        evidence = read_evidence(trial_folder, self.attempts_folders)
        trajectory = evidence.trajectory
        return StepPage(
            offset=offset,
            total_steps=len(trajectory.steps),
            has_unreadable_lines=trajectory.has_unreadable_lines,
            steps=_with_screen_changes(
                trajectory.steps[offset : offset + limit], trial_folder, evidence
            ),
        )

    def read_diagnosis(self, job_id: str, trial_name: str) -> Diagnosis:
        trial_folder = self._find_trial_folder(job_id, trial_name)
        job_state = _read_job_state(trial_folder.parent)
        evidence = read_evidence(trial_folder, self.attempts_folders)
        trial = read_trial_detail(trial_folder, job_id, job_state, evidence)
        world_folder = evidence.world_folder
        changes = read_world_changes(world_folder) if world_folder else None
        passing_runs = (
            [] if changes is None else self._read_passing_changes(trial_folder, trial)
        )
        return diagnose(
            RunRecord(
                trial=trial,
                steps=_with_screen_changes(
                    evidence.trajectory.steps, trial_folder, evidence
                ),
                agent_summary=read_agent_summary(trial_folder),
                script_log=read_script_log(trial_folder),
                world_changes=None
                if changes is None
                else mark_seen_in_passing_runs(changes, passing_runs),
                unusual_changes=describe_unusual_changes(changes or [], passing_runs),
                grade_differences=read_grade_differences(trial_folder),
            )
        )

    def _read_passing_changes(
        self, trial_folder: Path, trial: TrialSummary
    ) -> list[list[WorldChange]]:
        """What each passing run of the same task, in the same job, changed."""
        passing_changes = []
        for other_folder in _list_harbor_folders(trial_folder.parent):
            other_trial = read_trial_summary(other_folder, JobState.FINISHED)
            if (
                other_folder == trial_folder
                or other_trial.task != trial.task
                or other_trial.status is not TrialStatus.PASSED
            ):
                continue
            world_folder = read_evidence(
                other_folder, self.attempts_folders
            ).world_folder
            if world_folder is None:
                continue
            changes = read_world_changes(world_folder)
            if changes is not None:
                passing_changes.append(changes)
        return passing_changes

    def find_trial_file(
        self,
        job_id: str,
        trial_name: str,
        folder_kind: Literal["trial", "attempt"],
        relative_path: str,
    ) -> Path:
        folder: Path | None = self._find_trial_folder(job_id, trial_name)
        if folder_kind == "attempt" and folder is not None:
            folder = read_evidence(folder, self.attempts_folders).attempt_folder
        found_file = find_file_inside(folder, relative_path) if folder else None
        if found_file is None:
            raise NotFoundError("No such file in this trial")
        return found_file

    def _read_all_rollouts(self) -> list[Rollout]:
        return [rollout for job in self._read_all_jobs() for rollout in job.trials]

    def _read_all_jobs(self) -> list[JobDetail]:
        return [
            _read_job_folder(job_id, job_folder)
            for job_id, job_folder in self._job_folders_by_id().items()
        ]

    def list_running(self) -> list[LiveRollout]:
        """Rollouts in progress, the oldest first."""
        running = [
            rollout
            for rollout in self._read_all_rollouts()
            if rollout.status is TrialStatus.RUNNING
        ]
        running.sort(key=lambda rollout: rollout.started_at or datetime.now(UTC))
        return [
            describe_live_rollout(
                rollout,
                self._read_evidence(rollout.job_id, rollout.name).trajectory.steps,
            )
            for rollout in running
        ]

    def read_performance(self, job_id: str, trial_name: str) -> Performance:
        trial_folder = self._find_trial_folder(job_id, trial_name)
        trajectory = self._read_evidence(job_id, trial_name).trajectory
        return read_performance(
            trial_folder,
            read_trial_summary(trial_folder, _read_job_state(trial_folder.parent)),
            trajectory.steps,
            trajectory.reasoning_tokens,
        )

    def _read_evidence(self, job_id: str, trial_name: str) -> Evidence:
        trial_folder = self._find_trial_folder(job_id, trial_name)
        return read_evidence(trial_folder, self.attempts_folders)

    def _job_folders_by_id(self) -> dict[str, Path]:
        """Ids start with the position of the folder given, since job names can repeat."""
        return {
            f"{position}-{job_folder.name}": job_folder
            for position, jobs_folder in enumerate(self.jobs_folders, start=1)
            for job_folder in _list_harbor_folders(jobs_folder)
        }

    def _find_job_folder(self, job_id: str) -> Path:
        job_folder = self._job_folders_by_id().get(job_id)
        if job_folder is None:
            raise NotFoundError("No such job")
        return job_folder

    def _find_trial_folder(self, job_id: str, trial_name: str) -> Path:
        # Matching against a listing means a name can never point somewhere else.
        for trial_folder in _list_harbor_folders(self._find_job_folder(job_id)):
            if trial_folder.name == trial_name:
                return trial_folder
        raise NotFoundError("No such trial")


def _read_job_folder(job_id: str, job_folder: Path) -> JobDetail:
    result = read_json_object(job_folder / "result.json")
    job_state = _read_job_state(job_folder)
    trials = [
        Rollout(
            **read_trial_summary(trial_folder, job_state).model_dump(),
            job_id=job_id,
            job_name=job_folder.name,
        )
        for trial_folder in _list_harbor_folders(job_folder)
    ]
    planned_trials = number_or_none(nested_value(result, "n_total_trials"))
    return JobDetail(
        id=job_id,
        name=job_folder.name,
        parent_folder=str(job_folder.parent),
        state=job_state,
        started_at=time_or_none(nested_value(result, "started_at")),
        planned_trials=None if planned_trials is None else int(planned_trials),
        tasks=sorted({trial.task for trial in trials}),
        models=sorted(
            {trial.model for trial in trials if trial.model and not trial.script}
        ),
        counts=count_statuses(trials),
        cost=add_recorded_costs(trials),
        groups=group_results(trials),
        trials=trials,
    )


def _with_screen_changes(
    steps: list[Step], trial_folder: Path, evidence: Evidence
) -> list[Step]:
    def find_file(file: TrialFile) -> Path | None:
        folder = trial_folder if file.folder == "trial" else evidence.attempt_folder
        return find_file_inside(folder, file.path) if folder else None

    return add_screen_changes(steps, find_file)


def _list_harbor_folders(parent_folder: Path) -> list[Path]:
    """Subfolders that Harbor wrote: jobs and trials both have one of these files."""
    return [
        folder
        for folder in list_subfolders(parent_folder)
        if (folder / "config.json").is_file() or (folder / "result.json").is_file()
    ]


def _read_job_state(job_folder: Path) -> JobState:
    result = read_json_object(job_folder / "result.json")
    return classify_job(result, lambda: time.time() - last_write_time(job_folder))
