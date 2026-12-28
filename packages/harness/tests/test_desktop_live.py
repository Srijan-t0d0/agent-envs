"""Live Docker acceptance is explicitly opt-in and requires immutable images."""

import asyncio
import os
from pathlib import Path
from typing import Any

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


@pytest.mark.skipif(
    os.environ.get("HARNESS_DESKTOP_TESTS") != "1"
    or not os.environ.get("HARNESS_DESKTOP_IMAGE")
    or not os.environ.get("HARNESS_DESKTOP_FIREWALL_IMAGE"),
    reason="set HARNESS_DESKTOP_TESTS=1 and both desktop image IDs to run live tests",
)
def test_desktop_agent_loop_scripted_provider(tmp_path: Path) -> None:
    """The model loop on a real desktop, driven by a fixed script (no model)."""
    import json

    from harness.desktop_agent import run_desktop_agent
    from harness.desktop_isolation import isolation
    from harness.desktop_runtime import Desktop
    from harness.desktop_session import resource_audit
    from harness.desktop_tasks import INSTRUCTION, NOTE
    from harness.provider import ScriptedProvider

    steps = [
        {"kind": "click", "x": 200, "y": 180},
        {"kind": "type", "text": NOTE},
        {"kind": "press", "key": "Control+S"},
        {"kind": "type", "text": "/workspace/note.txt"},
        {"kind": "click", "x": 1047, "y": 692},
        {"kind": "wait", "ms": 500},
        {"kind": "done"},
    ]
    provider = ScriptedProvider(
        [
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": f"c{i}",
                        "type": "function",
                        "function": {
                            "name": "computer_action",
                            "arguments": json.dumps(step),
                        },
                    }
                ],
            }
            for i, step in enumerate(steps)
        ]
    )

    async def attempt() -> dict[str, Any]:
        desktop = Desktop(
            tmp_path,
            os.environ["HARNESS_DESKTOP_IMAGE"],
            os.environ["HARNESS_DESKTOP_FIREWALL_IMAGE"],
        )
        try:
            await desktop.start()
            await isolation(desktop)
            return await run_desktop_agent(
                provider, INSTRUCTION, desktop, NOTE.encode(), frame="pixels"
            )
        finally:
            if desktop.path.exists() and desktop.receipt.get("state") != "removed":
                await desktop.close()

    summary = asyncio.run(attempt())
    assert summary["stop_reason"] == "done"
    assert summary["rejected_actions"] == 0
    assert summary["grade"]["pass"] is True
    assert summary["grade"]["source"] == "independent_host_bytes"
    assert summary["cleanup_status"] == "removed"
    assert asyncio.run(resource_audit(tmp_path))["no_owned_resources"]
