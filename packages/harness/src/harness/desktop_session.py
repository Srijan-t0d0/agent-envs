"""Own one attempt on an XFCE desktop from start to removal, and audit what is left."""

import re
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from harness.desktop import LABEL, command
from harness.desktop_isolation import isolation
from harness.desktop_profiles import XFCE
from harness.desktop_runtime import Desktop
from harness.desktop_tasks import FileTask
from harness.evidence import save


async def run_on_desktop(
    artifacts: Path,
    image: str,
    firewall_image: str,
    task: FileTask,
    drive: Callable[[Desktop], Awaitable[dict[str, Any]]],
    *,
    app_port: int | None = None,
) -> dict[str, Any]:
    """Own one verified XFCE desktop around drive, and always leave a summary.

    drive returns its summary. A desktop it left running is graded and removed
    here. The caller may trust other state the desktop's browser can write only if
    the summary's cleanup_errors is empty.
    """
    artifacts.mkdir(parents=True, exist_ok=True)
    desktop = Desktop(
        artifacts,
        image,
        firewall_image,
        profile=XFCE,
        files=task.start,
        app_port=app_port,
    )
    summary: dict[str, Any] = {
        "stop_reason": "desktop_error",
        "infrastructure_failure": True,
        "error": None,
    }
    cleanup_errors: list[dict[str, str]] = []
    try:
        await desktop.start(timeout=60)
        await isolation(desktop)
        summary = await drive(desktop)
        if desktop.receipt.get("state") == "ready":
            summary["grade"] = await desktop.freeze_and_grade(task.expected)
    except Exception as error:  # noqa: BLE001 - reported through the summary
        summary["error"] = {"phase": "desktop", "type": type(error).__name__}
        summary["infrastructure_failure"] = True
    finally:
        if desktop.path.exists() and desktop.receipt.get("state") != "removed":
            try:
                await desktop.close()
            except Exception as error:  # noqa: BLE001
                cleanup_errors.append(
                    {"resource": desktop.ident, "type": type(error).__name__}
                )
        summary["cleanup_errors"] = cleanup_errors
        save(artifacts / "summary.json", summary)
    return summary


async def resource_audit(root: Path) -> dict[str, Any]:
    """What attempts under root left behind; others may be running beside them."""
    # An attempt's directory is named by its id, and exists before its resources.
    owned = {
        path.name
        for path in root.rglob("*")
        if re.fullmatch(r"[0-9a-f]{32}", path.name) and path.is_dir()
    }
    remaining = {}
    others = 0
    for kind in ("container", "network"):
        listed = await command(
            kind,
            "ls",
            *([] if kind == "network" else ["-a"]),
            *("--filter", f"label={LABEL}"),
            *("--format", f'{{{{.ID}}}} {{{{.Label "{LABEL}"}}}}'),
        )
        rows = [line.split() for line in listed.decode().splitlines()]
        remaining[kind] = [row[0] for row in rows if row[-1] in owned]
        others += len(rows) - len(remaining[kind])
    result = {
        "remaining": remaining,
        "other_attempts_resources": others,
        "no_owned_resources": not any(remaining.values()),
    }
    save(root / "resource-audit.json", result)
    return result
