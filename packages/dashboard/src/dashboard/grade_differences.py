"""Reads what the grader says is wrong, in the shapes our graders write."""

from pathlib import Path
from typing import Any

from dashboard.files import read_json_object
from dashboard.json_values import nested_value, readable_text
from dashboard.models import GradeDifference

AGENT_SUMMARY_PATHS = (
    "agent/desktop/summary.json",
    "agent/browser/summary.json",
    "agent/mcp/summary.json",
    "agent/summary.json",
)


def read_agent_summary(trial_folder: Path) -> dict[str, Any] | None:
    for summary_path in AGENT_SUMMARY_PATHS:
        summary = read_json_object(trial_folder / summary_path)
        if summary is not None:
            return summary
    return None


def read_grade_differences(trial_folder: Path) -> list[GradeDifference]:
    file_grade = nested_value(read_agent_summary(trial_folder), "grade")
    issue_grade = read_json_object(trial_folder / "verifier/detail.json")
    return _file_differences(file_grade) + _issue_differences(issue_grade)


def _file_differences(file_grade: Any) -> list[GradeDifference]:
    """The desktop grader lists paths that are missing, unexpected or changed."""
    wanted_and_actual = {
        "missing": ("the file is there", "missing"),
        "unexpected": ("no such file", "the file is there"),
        "changed": ("contents as expected", "different contents"),
    }
    return [
        GradeDifference(subject=str(path), wanted=wanted, actual=actual)
        for problem, (wanted, actual) in wanted_and_actual.items()
        for path in nested_value(file_grade, problem) or []
    ]


def _issue_differences(issue_grade: Any) -> list[GradeDifference]:
    """The Gitea grader gives each wrong field of each issue."""
    issues = nested_value(issue_grade, "differences")
    differences = [
        GradeDifference(
            subject=f"Issue {number}, {field}",
            wanted=readable_text(nested_value(values, "wanted")),
            actual=readable_text(nested_value(values, "actual")),
        )
        for number, fields in (issues.items() if isinstance(issues, dict) else ())
        if isinstance(fields, dict)
        for field, values in fields.items()
    ]
    return differences + [
        GradeDifference(
            subject=f"Issue {number}", wanted="never edited", actual="edited"
        )
        for number in nested_value(issue_grade, "touched_out_of_scope") or []
    ]
