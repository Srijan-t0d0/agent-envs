"""Our own rules: statuses, missing values, totals, file access and event resume."""

import json
import os
from pathlib import Path
from typing import Any

import pytest

from dashboard.errors import NotFoundError
from dashboard.files import find_file_inside, safe_media_type
from dashboard.job_feed import JobFeed
from dashboard.job_store import JobStore
from dashboard.models import JobState, TrialStatus
from dashboard.status import STOPPED_AFTER_QUIET_SECONDS, classify_trial


def graded_result(reward: float, **other_fields: Any) -> dict[str, Any]:
    return {
        "task_name": "shop/refund",
        "agent_info": {"name": "agent"},
        "verifier_result": {"rewards": {"reward": reward}},
        "finished_at": "2026-12-01T10:00:05Z",
        **other_fields,
    }


def write_json(path: Path, content: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(content))


def make_job(
    jobs_folder: Path, trial_results: dict[str, Any], *, finished: bool = True
) -> Path:
    job_folder = jobs_folder / "job"
    write_json(
        job_folder / "result.json",
        {
            "started_at": "2026-12-01T10:00:00Z",
            "finished_at": "2026-12-01T11:00:00Z" if finished else None,
        },
    )
    for trial_name, result in trial_results.items():
        write_json(
            job_folder / trial_name / "config.json", {"agent": {"model_name": "m"}}
        )
        if result is not None:
            write_json(job_folder / trial_name / "result.json", result)
    return job_folder


@pytest.mark.parametrize(
    ("result", "state", "status"),
    [
        (graded_result(1), JobState.FINISHED, TrialStatus.PASSED),
        (graded_result(0), JobState.FINISHED, TrialStatus.FAILED),
        (graded_result(0.5), JobState.FINISHED, TrialStatus.FAILED),
        # A graded run that also hit its time limit keeps its grade.
        (
            graded_result(0, exception_info={"exception_type": "AgentTimeoutError"}),
            JobState.FINISHED,
            TrialStatus.FAILED,
        ),
        (
            {"exception_info": {"exception_type": "InfrastructureError"}},
            JobState.FINISHED,
            TrialStatus.NO_RESULT,
        ),
        (
            {"exception_info": {"exception_type": "CancelledError"}},
            JobState.STOPPED,
            TrialStatus.CANCELLED,
        ),
        (
            {"finished_at": "2026-12-01T10:00:00Z"},
            JobState.RUNNING,
            TrialStatus.NO_RESULT,
        ),
        (graded_result(float("nan")), JobState.FINISHED, TrialStatus.NO_RESULT),
        (None, JobState.RUNNING, TrialStatus.RUNNING),
        (None, JobState.STOPPED, TrialStatus.NO_RESULT),
        (None, JobState.FINISHED, TrialStatus.NO_RESULT),
    ],
)
def test_status(result: Any, state: JobState, status: TrialStatus) -> None:
    assert classify_trial(result, state)[0] is status


def test_totals_leave_out_trials_without_a_reward_or_cost(tmp_path: Path) -> None:
    make_job(
        tmp_path,
        {
            "a__1": graded_result(1, agent_result={"cost_usd": 0.02}),
            "a__2": graded_result(0, agent_result={"cost_usd": 0.03}),
            "a__3": graded_result(1, agent_result={"cost_usd": None}),
            "a__4": {
                "task_name": "shop/refund",
                "agent_info": {"name": "agent"},
                "exception_info": {"exception_type": "InfrastructureError"},
            },
        },
    )
    job = JobStore([tmp_path]).read_job("1-job")
    (group,) = job.groups
    assert (group.counts.trials, group.counts.graded, group.counts.passed) == (4, 3, 2)
    assert group.counts.no_result == 1
    assert group.cost.total_usd == pytest.approx(0.05)
    assert group.cost.trials_with_cost == 2
    ungraded = job.trials[3]
    assert ungraded.reward is None
    assert ungraded.cost_usd is None


def test_no_recorded_cost_is_not_zero(tmp_path: Path) -> None:
    make_job(tmp_path, {"a__1": graded_result(1)})
    (job,) = JobStore([tmp_path]).list_jobs()
    assert job.cost.total_usd is None
    assert job.cost.trials_with_cost == 0


def test_quiet_unfinished_job_is_stopped(tmp_path: Path) -> None:
    job_folder = make_job(tmp_path, {"a__1": None}, finished=False)
    store = JobStore([tmp_path])
    assert store.read_job("1-job").trials[0].status is TrialStatus.RUNNING
    for path in [job_folder, *job_folder.rglob("*")]:
        old_time = path.stat().st_mtime - STOPPED_AFTER_QUIET_SECONDS - 60
        os.utime(path, (old_time, old_time))
    assert store.read_job("1-job").state is JobState.STOPPED
    assert store.read_job("1-job").trials[0].status is TrialStatus.NO_RESULT


@pytest.mark.parametrize(
    "path",
    ["../secret.txt", "a/../../secret.txt", "/etc/hosts", "", "a", "a/link.txt",
     "linked/secret.txt", "a/inside.txt", "a\0"],
)  # fmt: skip
def test_file_outside_or_through_a_link_is_refused(tmp_path: Path, path: str) -> None:
    root = tmp_path / "trial"
    (root / "a").mkdir(parents=True)
    (tmp_path / "secret.txt").write_text("secret")
    (root / "a" / "real.txt").write_text("fine")
    (root / "a" / "link.txt").symlink_to(tmp_path / "secret.txt")
    (root / "a" / "inside.txt").symlink_to(root / "a" / "real.txt")
    (root / "linked").symlink_to(tmp_path)
    assert find_file_inside(root, path) is None
    assert find_file_inside(root, "a/real.txt") is not None


def test_names_only_match_real_folders(tmp_path: Path) -> None:
    make_job(tmp_path / "jobs", {"a__1": graded_result(1)})
    store = JobStore([tmp_path / "jobs"])
    for job_id, trial_name in (("1-..", "a__1"), ("1-job", ".."), ("2-job", "a__1")):
        with pytest.raises(NotFoundError):
            store.read_trial(job_id, trial_name)


def test_pages_and_scripts_are_not_served_as_such() -> None:
    assert safe_media_type(Path("obs.png")) == "image/png"
    assert safe_media_type(Path("log.py")).startswith("text/plain")
    for name in ("page.html", "drawing.svg", "world.db", "noextension"):
        assert safe_media_type(Path(name)) == "application/octet-stream"


def test_attempt_screenshots_need_the_trial_named_in_trial_json(tmp_path: Path) -> None:
    trial = make_job(tmp_path / "jobs", {"a__1": graded_result(1)}) / "a__1"
    events = [
        {"event": "agent_attempt", "attempt_id": "abc", "instruction": "Do it."},
        {"event": "observation", "observation_id": "o1", "image": "o1.png"},
        {"event": "agent_decision", "observation_id": "o1", "reply": {"content": "Hi"}},
    ]
    log = trial / "agent/desktop/trajectory.jsonl"
    log.parent.mkdir(parents=True)
    log.write_text("\n".join(map(json.dumps, events)) + '\n{"event": "agent_dec')
    attempt = tmp_path / "attempts" / "x"
    write_json(attempt / "trial.json", {"trial": "someone-else__1"})
    (attempt / "agent/abc").mkdir(parents=True)
    (attempt / "agent/abc/o1.png").write_bytes(b"png")
    store = JobStore([tmp_path / "jobs"], [tmp_path / "attempts"])
    assert store.read_trial("1-job", "a__1").screenshots == "missing"

    write_json(attempt / "trial.json", {"trial": "a__1"})
    earlier_try = tmp_path / "attempts" / "earlier"  # sorts first, and was retried
    write_json(earlier_try / "trial.json", {"trial": "a__1"})
    (earlier_try / "agent/old").mkdir(parents=True)
    page = store.read_steps("1-job", "a__1", 0, 10)
    assert page.has_unreadable_lines
    before = page.steps[0].screenshot_before
    assert before is not None
    assert (
        store.find_trial_file("1-job", "a__1", before.folder, before.path).name
        == "o1.png"
    )


def test_a_database_saved_by_harbor_is_compared(tmp_path: Path) -> None:
    job_folder = make_job(tmp_path, {"trial": graded_result(0)})
    saved = job_folder / "trial" / "artifacts" / "evidence"
    write_json(saved / "baseline.json", {"messages": []})
    write_json(
        saved / "final-state.json", {"messages": [{"channel_id": "C1", "ts": 1}]}
    )
    store = JobStore([tmp_path])
    (job,) = store.list_jobs()
    changes = store.read_diagnosis(job.id, "trial").world_changes
    assert changes is not None and [change.table for change in changes] == ["message"]


def test_feed_resumes_after_the_last_seen_event(tmp_path: Path) -> None:
    make_job(tmp_path, {"a__1": None, "a__2": None}, finished=False)
    store, feed = JobStore([tmp_path]), JobFeed(max_kept_events=2)

    def finish_trial(trial_name: str, reward: float) -> None:
        write_json(tmp_path / "job" / trial_name / "result.json", graded_result(reward))
        feed.record_changes(store.read_job("1-job"))

    feed.record_changes(store.read_job("1-job"))
    ((start, first),) = feed.events_after(None)
    assert first.kind == "snapshot"
    assert feed.events_after(start) == []

    finish_trial("a__1", 1)
    finish_trial("a__2", 0)
    seen = feed.events_after(start)
    assert [(event.trial_name, event.trial_status) for _, event in seen] == [
        ("a__1", "passed"),
        ("a__2", "failed"),
    ]
    assert [event.trial_name for _, event in feed.events_after(seen[0][0])] == ["a__2"]

    # Too old for the kept history, from another server run, or nonsense: start over.
    finish_trial("a__1", 0)
    for unusable_id in (start, "feedface-1", f"{feed.feed_id}-99", "x"):
        assert [event.kind for _, event in feed.events_after(unusable_id)] == [
            "snapshot"
        ]
