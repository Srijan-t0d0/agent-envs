"""What the grader does with an attempt it cannot trust."""

from pathlib import Path

import pytest

from gitea_world.grading import check_no_outage


def test_an_outage_stops_grading(tmp_path: Path) -> None:
    outage_log = tmp_path / "outages.log"
    outage_log.write_text("")
    check_no_outage(outage_log)
    outage_log.write_text("ConnectError on GET /issues\n")
    with pytest.raises(SystemExit, match="unreachable 1 times"):
        check_no_outage(outage_log)


def test_missing_outage_log_is_not_taken_as_healthy(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        check_no_outage(tmp_path / "outages.log")
