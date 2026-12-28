"""Trusted, opt-in desktop checks. No acting-driver shell or model access."""

import asyncio
import json
import sys
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from harness.desktop_agent import FULL, run_desktop_agent
from harness.desktop_isolation import ISOLATION_PROBE, isolation
from harness.desktop_runtime import Desktop
from harness.desktop_session import run_on_desktop
from harness.desktop_tasks import FILED, INVOICE
from harness.evidence import save
from harness.provider import ScriptedProvider

NOTE = "Synthetic desktop fixture.\nQuoted: \"hello\" and 'world'.\nUnicode: café — 日本語\n"
# The graded task in words: exact NOTE bytes saved at /workspace/note.txt.
INSTRUCTION = (
    "In the open text editor, enter exactly the text below, then save it as "
    "/workspace/note.txt. The text is three lines and ends with a newline. "
    "As a JSON string it is: " + json.dumps(NOTE, ensure_ascii=False) + "\n\n" + NOTE
)


async def scripted(
    act: Callable[[dict[str, Any]], Awaitable[None]], text: str = NOTE
) -> None:
    # Fixed image layout: editor content starts below menus at y=140.
    # Save As opens with Name focused; absolute path avoids folder assumptions.
    actions: list[dict[str, Any]] = [
        {"kind": "click", "x": 200, "y": 180},
        {"kind": "type", "text": text},
        {"kind": "press", "key": "Control+S"},
        {"kind": "type", "text": "/workspace/note.txt"},
        {"kind": "click", "x": 1047, "y": 692},
        {"kind": "wait", "ms": 500},
    ]
    for action in actions:
        await act(action)


# Coordinates assume the file manager's start layout (guest.py FILES).
FILE_THE_INVOICE: list[dict[str, Any]] = [
    {"kind": "double_click", "x": 576, "y": 250},  # Inbox
    {"kind": "wait", "ms": 800},
    {"kind": "double_click", "x": 712, "y": 250},  # scan-003.txt, in the editor
    {"kind": "wait", "ms": 1000},
    {"kind": "wait", "ms": 500},
    {"kind": "press", "key": "Alt+F4"},
    {"kind": "wait", "ms": 500},
    {"kind": "click", "x": 712, "y": 250},
    {"kind": "press", "key": "Control+X"},
    {"kind": "press", "key": "Alt+ArrowUp"},
    {"kind": "wait", "ms": 800},
    {"kind": "double_click", "x": 440, "y": 250},  # Archive
    {"kind": "wait", "ms": 800},
    {"kind": "press", "key": "Control+V"},
    {"kind": "wait", "ms": 1000},
    {"kind": "right_click", "x": 576, "y": 250},
    {"kind": "wait", "ms": 500},
    {"kind": "click", "x": 639, "y": 461},  # Rename...
    {"kind": "wait", "ms": 500},
    {"kind": "press", "key": "Control+A"},
    {"kind": "type", "text": Path(FILED).name},
    {"kind": "press", "key": "Enter"},
    {"kind": "wait", "ms": 800},
    # A drag that must not change any file: move the window and put it back.
    {"kind": "drag", "x": 500, "y": 133, "to_x": 420, "to_y": 170},
    {"kind": "drag", "x": 420, "y": 170, "to_x": 500, "to_y": 133},
]


def script_provider(steps: list[dict[str, Any]]) -> ScriptedProvider:
    """Fixed steps, then done, sent as a model's tool calls would be."""
    return ScriptedProvider(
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
            for i, step in enumerate([*steps, {"kind": "done"}])
        ]
    )


async def acceptance(root: Path, image: str, firewall_image: str) -> dict[str, Any]:
    root.mkdir(parents=True, exist_ok=False)
    results: dict[str, Any] = {
        "model_calls": 0,
        "human_intervention": False,
        "attempts": {},
    }
    # A and B are live together; no test cleanup may affect its peer.
    a, b = Desktop(root, image, firewall_image), Desktop(root, image, firewall_image)
    try:
        await a.start()
        results["attempts"]["A"] = a.ident
        await b.start()
        results["attempts"]["B"] = b.ident
        results["isolation"] = await isolation(a)
        await scripted(a.executor.act)
        changes = {
            name: (a.path / f"obs-{before:04d}.png").read_bytes()
            != (a.path / f"obs-{after:04d}.png").read_bytes()
            for name, before, after in (
                ("type", 2, 3),
                ("save_shortcut", 3, 4),
                ("dialog_save_click", 5, 6),
            )
        }
        save(a.path / "visible-changes.json", changes)
        assert all(changes.values())
        results["visible_changes"] = changes
        # Before B acts: exact output is absent and its untouched editor remains untitled.
        peer_ready = json.loads(
            await b.executor.guest(
                "/usr/bin/python3", "/opt/desktop/guest.py", "readiness"
            )
        )
        peer_probe = json.loads(
            await b.executor.guest("/usr/bin/python3", "-c", ISOLATION_PROBE)
        )
        assert peer_probe["workspace_entries"] == []
        assert peer_ready["editor"]["title"].startswith("Untitled")
        await b.executor.capture()
        save(
            b.path / "peer-before-actions.json",
            {"ready": peer_ready, "probe": peer_probe},
        )
        results["A_grade"] = await a.freeze_and_grade(NOTE.encode())
        assert results["A_grade"]["pass"]
        await a.close()
        # No select-all: exact B bytes prove no earlier A note was in B's buffer.
        await scripted(b.executor.act, "Independent peer B.\n")
        results["B_grade"] = await b.freeze_and_grade(b"Independent peer B.\n")
        assert results["B_grade"]["pass"]
        results["peer_survived_A_removal"] = True
    finally:
        original = sys.exception()
        closed = await asyncio.gather(a.close(), b.close(), return_exceptions=True)
        if original is None:
            for error in closed:
                if isinstance(error, BaseException):
                    raise error
    for label, text, expected_pass in [
        ("C", "Fresh reset C.\n", True),
        ("do_nothing", None, False),
        ("wrong_content", "Wrong synthetic note.\n", False),
    ]:
        desktop = Desktop(root, image, firewall_image)
        results["attempts"][label] = desktop.ident
        try:
            await desktop.start()
            check = json.loads(
                await desktop.executor.guest("/usr/bin/python3", "-c", ISOLATION_PROBE)
            )
            assert check["workspace_entries"] == []
            if text is not None:
                await scripted(desktop.executor.act, text)
            expected = (
                text.encode() if label == "C" and text is not None else NOTE.encode()
            )
            grade = await desktop.freeze_and_grade(expected)
            assert grade is not None and grade["pass"] is expected_pass
            results[label] = {"grade": grade, "fresh_workspace": True}
        finally:
            await desktop.close()
    results["pass"] = True
    save(root / "acceptance.json", results)
    return results


async def xfce_scripted(
    root: Path, image: str, firewall_image: str, steps: list[dict[str, Any]]
) -> dict[str, Any]:
    """One invoice attempt through the real agent loop, with no model."""

    async def drive(desktop: Desktop) -> dict[str, Any]:
        return await run_desktop_agent(
            script_provider(steps),
            INVOICE.instruction,
            desktop,
            INVOICE.expected,
            frame="pixels",
            surface=FULL,
        )

    return await run_on_desktop(root, image, firewall_image, INVOICE, drive)


async def xfce_acceptance(
    root: Path, image: str, firewall_image: str
) -> dict[str, Any]:
    """The right steps pass; doing nothing and filing under the old name fail."""
    root.mkdir(parents=True, exist_ok=False)
    # Everything except typing the new name: the move without the rename.
    unrenamed = [step for step in FILE_THE_INVOICE if step["kind"] != "type"]
    cases = {
        "right": FILE_THE_INVOICE,
        "do_nothing": [],
        "not_renamed": unrenamed,
    }
    results: dict[str, Any] = {"model_calls": 0, "human_intervention": False}
    for name, steps in cases.items():
        summary = await xfce_scripted(root / name, image, firewall_image, steps)
        results[name] = {
            key: summary.get(key)
            for key in ("attempt_id", "stop_reason", "error", "grade", "cleanup_status")
        }
        grade = summary["grade"]
        assert summary["stop_reason"] == "done" and summary["error"] is None
        assert summary["cleanup_status"] == "removed"
        assert grade is not None and grade["pass"] is (name == "right")
        if name == "not_renamed":
            assert grade["missing"] == [FILED]
            assert grade["unexpected"] == ["Archive/scan-003.txt"]
    results["pass"] = True
    save(root / "acceptance.json", results)
    return results
