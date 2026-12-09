"""Live Docker acceptance is explicitly opt-in and requires immutable images."""

import asyncio
import os
from pathlib import Path

import pytest

from harness.desktop_check import acceptance
from harness.desktop_faults import failure_checks


@pytest.mark.skipif(
    os.environ.get("HARNESS_DESKTOP_TESTS") != "1"
    or not os.environ.get("HARNESS_DESKTOP_IMAGE")
    or not os.environ.get("HARNESS_DESKTOP_FIREWALL_IMAGE"),
    reason="set HARNESS_DESKTOP_TESTS=1 and both desktop image IDs to run live tests",
)
def test_desktop_live(tmp_path: Path) -> None:
    image = os.environ["HARNESS_DESKTOP_IMAGE"]
    firewall_image = os.environ["HARNESS_DESKTOP_FIREWALL_IMAGE"]
    assert asyncio.run(acceptance(tmp_path / "acceptance", image, firewall_image))[
        "pass"
    ]
    assert asyncio.run(failure_checks(tmp_path / "faults", image, firewall_image))[
        "pass"
    ]
