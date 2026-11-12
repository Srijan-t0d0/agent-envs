"""Exact-identity reconciliation after exclusive supervisor ownership is acquired."""

import asyncio
import json
import os
import signal
from pathlib import Path
from typing import Any

from chatter_rollout.attempt import command
from harness.code_container import docker_command
from harness.evidence import save
from harness.sandbox import recover_sandbox

Message = dict[str, Any]


async def stop_recorded_process(record: Message, ident: str, role: str) -> None:
    if record.get("stopped") is True:
        return
    pid = record.get("pid")
    if type(pid) is not int or pid <= 1 or not record.get("start_time"):
        raise RuntimeError("Unresolved process intent; operator attention required")
    listing = (await command("ps", "-axo", "pid=,lstart=,command=")).decode()
    row = next(
        (
            line.strip()
            for line in listing.splitlines()
            if line.split() and line.split()[0] == str(pid)
        ),
        None,
    )
    if row is None:
        try:
            os.killpg(pid, 0)
        except ProcessLookupError:
            return
        raise RuntimeError(
            "Leader absent but process group persists; operator attention required"
        )
    expected = f"-m chatter_rollout.{role}"
    if (
        record["start_time"] not in row
        or expected not in row
        or f"--owner {ident}" not in row
    ):
        raise RuntimeError(
            "Recorded process identity mismatch; operator attention required"
        )
    os.killpg(pid, signal.SIGTERM)
    try:
        async with asyncio.timeout(15):
            while True:
                try:
                    os.killpg(pid, 0)
                except ProcessLookupError:
                    return
                await asyncio.sleep(0.05)
    except TimeoutError:
        os.killpg(pid, signal.SIGKILL)
    async with asyncio.timeout(3):
        while True:
            try:
                os.killpg(pid, 0)
            except ProcessLookupError:
                return
            await asyncio.sleep(0.05)


async def recover_attempt(root: Path, row: Message) -> Message:
    ident = row["id"]
    path = root / "artifacts" / ident
    cleanup: Message = {"status": "pending", "errors": [], "residual": []}
    result: Message = {
        "primary": {"outcome": "interrupted", "reason": "supervisor_lost"},
        "grade": None,
        "usage": None,
        "cost_usd": None,
        "writes_stopped": False,
        "cleanup": cleanup,
    }
    receipt_path = path / "attempt.json"
    if not receipt_path.exists():
        # Provisioning cannot start until durable creation intent exists.
        result["writes_stopped"] = True
        result["cleanup"]["status"] = "complete"
        return result
    protected = False
    final_valid = False
    pg: Message = {}
    name = f"chatter-rollout-{ident}-postgres"
    try:
        async with asyncio.timeout(65):
            if receipt_path.is_symlink() or path.is_symlink():
                raise RuntimeError("Symlink receipt; operator attention required")
            receipt = json.loads(receipt_path.read_text())
            config = row["config"]
            pg = receipt["postgres"]
            prefix = f"rollout-{ident}-code"
            if (
                receipt["attempt_id"] != ident
                or receipt["database"] != f"chatter_world_{ident}"
                or pg["name"] != name
                or pg["image"] != config["postgres_image"]
            ):
                raise RuntimeError(
                    "Resource intent mismatch; operator attention required"
                )
            # First stop the physical executor, not merely its stale metadata claim.
            processes = receipt.get("processes", {})
            resources = receipt.get("code_resources") or {}
            backend = resources.get("backend")
            primary = receipt.get("primary") or {}
            protected = (
                "execution" in processes
                or receipt.get("state") == "execution"
                or primary.get("phase") == "execution"
                or primary.get("outcome")
                in {"completed", "agent_error", "execution_error"}
                or receipt.get("baseline_intent") is True
                or (path / "baseline.json").exists()
            )
            final_path = path / "final-state.json"
            if not final_path.is_symlink() and final_path.is_file():
                try:
                    final_valid = isinstance(json.loads(final_path.read_text()), dict)
                except (OSError, ValueError):
                    pass
            stop_error: Exception | None = None
            for role in ("execution", "db", "app"):
                if role in processes:
                    try:
                        await stop_recorded_process(processes[role], ident, role)
                    except Exception as error:  # noqa: BLE001 - attempt every stop
                        stop_error = error
            if stop_error is not None and backend != "docker_sandbox":
                raise stop_error
            if backend == "docker_sandbox":
                if resources.get("prefix") != prefix or resources.get(
                    "image"
                ) != config.get("code_image"):
                    raise RuntimeError("Sandbox intent mismatch")
                sandbox_journal = path / "code-sandbox.json"
                if sandbox_journal.is_symlink():
                    raise RuntimeError("Symlink sandbox journal")
                if "execution" in processes or sandbox_journal.exists():
                    errors = await recover_sandbox(
                        sandbox_journal, prefix, config["code_image"]
                    )
                    if errors:
                        cleanup["errors"].extend(errors)
                        cleanup["residual"].append(prefix)
                        raise RuntimeError("Sandbox cleanup uncertain")
            elif backend is None:
                code_journal = path / "code-resources.json"
                intents: Message = {}
                if code_journal.exists():
                    if code_journal.is_symlink():
                        raise RuntimeError("Symlink code journal")
                    journal = json.loads(code_journal.read_text())
                    if journal["prefix"] != prefix or journal["image"] != config.get(
                        "code_image"
                    ):
                        raise RuntimeError("Code intent mismatch")
                    intents = journal["resources"]
                code_ids = (
                    (
                        await docker_command(
                            "container",
                            "ls",
                            "-a",
                            "-q",
                            "--no-trunc",
                            "--filter",
                            f"label=harness.attempt={prefix}",
                        )
                    )
                    .decode()
                    .split()
                )
                containers: list[Message] = []
                if code_ids:
                    allowed = {
                        f"{prefix}-{role}"
                        for role in ("gateway", "worker", "capture", "canary", "peer")
                    }
                    containers = json.loads(await docker_command("inspect", *code_ids))
                    if any(
                        item["Name"].lstrip("/") not in allowed
                        or item["Image"] != config.get("code_image")
                        or item["Config"]["Labels"].get("harness.attempt") != prefix
                        for item in containers
                    ):
                        raise RuntimeError("Code container identity mismatch")
                    for item in containers:
                        intent = intents.get(item["Name"].lstrip("/"), {})
                        if intent.get("id") is not None and intent["id"] != item["Id"]:
                            raise RuntimeError("Code creation ID mismatch")
                    await docker_command("rm", "--force", "--volumes", *code_ids)
                observed_names = (
                    {item["Name"].lstrip("/") for item in containers}
                    if code_ids
                    else set()
                )
                if any(
                    resource.get("state") == "creating"
                    and resource.get("id") is None
                    and name not in observed_names
                    for name, resource in intents.items()
                ):
                    raise RuntimeError("Code creation outcome remains unknown")
            else:
                raise RuntimeError("Unknown code backend")
            if stop_error is not None:
                raise stop_error
            result["writes_stopped"] = True
            if protected and not final_valid:
                raise RuntimeError(
                    "final-state.json missing or invalid; retain Postgres for operator snapshot and reconciliation"
                )
            ids = (
                (
                    await docker_command(
                        "container",
                        "ls",
                        "-a",
                        "-q",
                        "--no-trunc",
                        "--filter",
                        f"name=^/{name}$",
                    )
                )
                .decode()
                .split()
            )
            if not ids and pg["id"] is None:
                raise RuntimeError("Database creation outcome remains unknown")
            if ids:
                details = json.loads(await docker_command("inspect", *ids))[0]
                if (
                    details["Name"] != "/" + name
                    or details["Image"] != pg["image"]
                    or details["Config"]["Labels"].get("chatter.rollout") != ident
                    or (pg["id"] is not None and details["Id"] != pg["id"])
                ):
                    raise RuntimeError("Database container identity mismatch")
                await docker_command("rm", "--force", "--volumes", details["Id"])
            remaining_pg = (
                (
                    await docker_command(
                        "container",
                        "ls",
                        "-a",
                        "-q",
                        "--no-trunc",
                        "--filter",
                        f"label=chatter.rollout={ident}",
                    )
                )
                .decode()
                .split()
            )
            remaining_code = []
            if backend is None:
                remaining_code = (
                    (
                        await docker_command(
                            "container",
                            "ls",
                            "-a",
                            "-q",
                            "--no-trunc",
                            "--filter",
                            f"label=harness.attempt={prefix}",
                        )
                    )
                    .decode()
                    .split()
                )
            result["cleanup"]["residual"] = remaining_pg + remaining_code
            result["cleanup"]["status"] = (
                "complete" if not remaining_pg and not remaining_code else "failed"
            )
            result["cleanup"]["database_absent"] = not remaining_pg
    except Exception as error:  # noqa: BLE001 - uncertain identity is never deletion permission
        result["cleanup"]["status"] = "failed"
        result["cleanup"]["errors"].append(
            {"type": type(error).__name__, "operator_attention": True}
        )
        if protected and (not result["writes_stopped"] or not final_valid):
            reason = (
                "writes not confirmed stopped"
                if not result["writes_stopped"]
                else "final-state.json missing or invalid; operator snapshot and reconciliation required"
            )
            result["cleanup"]["retention_reason"] = reason
            result["cleanup"]["errors"].append(
                {
                    "resource": pg.get("id") or name,
                    "type": "RetainedForDiagnostics",
                    "reason": reason,
                }
            )
            result["cleanup"]["residual"].append(pg.get("id") or name)
    save(path / "recovery.json", result)
    return result
