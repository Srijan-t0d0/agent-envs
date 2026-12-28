"""Clean up an attempt whose supervisor was killed.

The attempt wrote down every name before using it, so its folder says what to look for.
A process is stopped only if its id, start time and arguments all match: process ids are
reused, and stopping somebody else's program is worse than leaving one of ours.
"""

import asyncio
import json
import signal
from pathlib import Path

from harness.evidence import save
from harness.sandbox import recover_sandbox
from rollout_engine.open_world import remove_world
from rollout_engine.processes import command, group_exists, group_gone, signal_group
from rollout_engine.receipt import Message
from rollout_engine.settings import ClusterSettings
from rollout_engine.world import project_name


async def stop_recorded_process(record: Message, ident: str) -> None:
    if record.get("stopped") is True:
        return
    pid = record.get("pid")
    if type(pid) is not int or pid <= 1:
        raise RuntimeError("a program may have been started but was not recorded")
    listing = (await command("ps", "-axo", "pid=,lstart=,command=")).decode()
    row = next(
        (line for line in listing.splitlines() if line.split()[:1] == [str(pid)]), None
    )
    if row is None:
        if group_exists(pid):
            raise RuntimeError("the program is gone but its children are not")
        return
    if not record.get("start_time") or record["start_time"] not in row:
        raise RuntimeError("another program has this process id")
    if ident not in row:
        raise RuntimeError("the program does not belong to this attempt")
    signal_group(pid, signal.SIGTERM)
    try:
        async with asyncio.timeout(15):
            await group_gone(pid)
    except TimeoutError:
        signal_group(pid, signal.SIGKILL)
        async with asyncio.timeout(3):
            await group_gone(pid)


async def recover_attempt(root: Path, row: Message) -> Message:
    """Stop and remove what is left. The result is graded only by running it again."""
    ident = row["id"]
    path = root / "artifacts" / ident
    cleanup: Message = {"status": "failed", "errors": [], "residual": []}
    result: Message = {
        "primary": {"outcome": "interrupted", "reason": "supervisor_lost"},
        "grade": None,
        "usage": None,
        "cost_usd": None,
        "writes_stopped": False,
        "cleanup": cleanup,
    }
    if not (path / "attempt.json").exists():
        # Nothing is created before the receipt is saved.
        result["writes_stopped"] = True
        cleanup["status"] = "complete"
        return result
    try:
        receipt = json.loads((path / "attempt.json").read_text())
        if receipt["attempt_id"] != ident or receipt["project"] != project_name(ident):
            raise RuntimeError("the receipt belongs to another attempt")
        # Kept so that an agent that already had its result does not get another try.
        result["saved"] = {key: receipt.get(key) for key in ("primary", "grade")}
        settings = json.loads((path / "settings.json").read_text())
        # Attempts from before there were clusters do not have this setting.
        cluster = ClusterSettings.read(settings.get("cluster"))
        for role, record in receipt["processes"].items():
            try:
                await stop_recorded_process(record, ident)
            except Exception as error:  # noqa: BLE001 - try to stop every one
                cleanup["errors"].append(
                    {
                        "resource": role,
                        "type": type(error).__name__,
                        "reason": str(error),
                    }
                )
        # The agent's code must be gone even if a program could not be stopped.
        if receipt["sandbox"] and (path / "code-sandbox.json").exists():
            cleanup["errors"] += await recover_sandbox(
                path / "code-sandbox.json",
                receipt["sandbox"],
                settings["agent"]["image"],
            )
        # A program that may still run could create more, so keep what it works on.
        if not cleanup["errors"]:
            result["writes_stopped"] = True
            async with asyncio.timeout(120):
                cleanup["residual"] = await remove_world(ident, cluster)
            if not cleanup["residual"]:
                cleanup["status"] = "complete"
    except Exception as error:  # noqa: BLE001 - a person has to look at this one
        cleanup["errors"].append({"type": type(error).__name__, "reason": str(error)})
    save(path / "recovery.json", result)
    return result
