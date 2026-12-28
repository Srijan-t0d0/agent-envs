"""One trusted visual attempt with durable resource intent and bounded teardown."""

import asyncio
import json
import os
import re
import signal
import socket
import sys
import uuid
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy.engine import URL

from chatter_rollout.scenario import ACTOR, SCENARIOS, VERSION
from harness.docker_cli import docker_command, read_capped
from harness.errors import IsolationError
from harness.evidence import save
from harness.sandbox import recover_sandbox

Message = dict[str, Any]


def grade(scenario: str, baseline: Message, final: Message | None) -> bool | None:
    return SCENARIOS[scenario].grade(baseline, final)


def environment() -> dict[str, str]:
    return {
        key: os.environ[key]
        for key in ("PATH", "HOME", "PYTHONPATH", "LANG")
        if key in os.environ
    }


class OwnedProcess:
    def __init__(self, process: asyncio.subprocess.Process) -> None:
        self.process = process
        self.stopped = False

    async def stop(self) -> bool:
        """Stop the entire owned session, even when its initial process has exited."""
        if self.stopped:
            return False
        escalated = False
        try:
            os.killpg(self.process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            async with asyncio.timeout(14):
                await self.process.wait()
        except TimeoutError:
            escalated = True
        # A driver/browser child may outlive a successfully exited parent.
        try:
            os.killpg(self.process.pid, signal.SIGKILL)
            escalated = True
        except ProcessLookupError:
            pass
        async with asyncio.timeout(2):
            await self.process.wait()
        async with asyncio.timeout(2):
            while True:
                try:
                    os.killpg(self.process.pid, 0)
                except ProcessLookupError:
                    break
                await asyncio.sleep(0.02)
        self.stopped = True
        return escalated


async def spawn(*args: str, env: dict[str, str] | None = None) -> OwnedProcess:
    creation = asyncio.create_task(
        asyncio.create_subprocess_exec(
            *args,
            env=env or environment(),
            start_new_session=True,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
    )
    cancelled = False
    while True:
        try:
            process = OwnedProcess(await asyncio.shield(creation))
            break
        except asyncio.CancelledError:
            cancelled = True
    if cancelled:
        stopper = asyncio.create_task(process.stop())
        while True:
            try:
                await asyncio.shield(stopper)
                break
            except asyncio.CancelledError:
                pass
        raise asyncio.CancelledError
    return process


async def command(
    *args: str, env: dict[str, str] | None = None, timeout: float = 30
) -> bytes:
    owned = await spawn(*args, env=env)
    assert owned.process.stdout is not None
    try:
        async with asyncio.timeout(timeout):
            output = await read_capped(owned.process.stdout, 4 * 1024 * 1024)
            if await owned.process.wait() != 0:
                raise RuntimeError("Owned subprocess failed; diagnostics withheld")
            return output
    finally:
        await owned.stop()


async def run_attempt(
    root: Path,
    *,
    postgres_image: str,
    frontend: Path,
    mode: str = "visual",
    scenario: str = "post-v1",
    code_image: str | None = None,
    attempt_id: str | None = None,
    fault: str = "none",
    setup_timeout: float = 60,
    execution_timeout: float | None = None,
    verification_timeout: float = 35,
    cleanup_timeout: float = 45,
    external_agent: Callable[[str, Path], Awaitable[None]] | None = None,
) -> Message:
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", postgres_image):
        raise ValueError("Supply an immutable, already local PostgreSQL image ID")
    if mode not in {"visual", "browser_code", "mcp", "desktop"}:
        raise ValueError("Unsupported agent mode")
    if scenario not in SCENARIOS:
        raise ValueError("Unknown scenario")
    # The owned scripted executor (custom queue) covers only the original task.
    if external_agent is None and (mode in {"mcp", "desktop"} or scenario != "post-v1"):
        raise ValueError("This mode or scenario requires an external agent")
    task = SCENARIOS[scenario]
    if mode == "browser_code" and (
        code_image is None or not re.fullmatch(r"sha256:[0-9a-f]{64}", code_image)
    ):
        raise ValueError("Code mode requires an immutable local gateway/worker image")
    if attempt_id is not None and not re.fullmatch(r"[0-9a-f]{32}", attempt_id):
        raise ValueError("Invalid attempt ID")
    if fault not in {"none", "setup", "setup_hold", "agent", "hold", "cleanup"}:
        raise ValueError("Unknown injected fault")
    if not (frontend / "index.html").is_file():
        raise ValueError("Build the frontend into an owned directory first")
    if execution_timeout is None:
        execution_timeout = 300 if mode == "browser_code" else 50
    # A desktop attempt is bounded by its steps, so its time limit is a wide net.
    if not 0 < execution_timeout <= (1800 if mode == "desktop" else 300) or any(
        not 0 < bound <= 300
        for bound in (setup_timeout, verification_timeout, cleanup_timeout)
    ):
        raise ValueError(
            "Phase deadlines must be positive and at most 300 seconds "
            "(1800 for desktop execution)"
        )
    ident = attempt_id or uuid.uuid4().hex
    path = root / ident
    path.mkdir(parents=True, exist_ok=False)
    path.chmod(0o700)
    name = f"chatter-rollout-{ident}-postgres"
    database = f"chatter_world_{ident}"
    code_prefix = f"rollout-{ident}-code"
    code_names = [
        f"{code_prefix}-{role}"
        for role in ("gateway", "worker", "capture", "canary", "peer")
    ]
    receipt: Message = {
        "attempt_id": ident,
        "agent_mode": mode,
        "code_resources": {
            "prefix": code_prefix,
            "backend": "docker_sandbox",
            "journal": "code-sandbox.json",
            "names": code_names,
            "image": code_image,
        }
        if mode == "browser_code"
        else None,
        "scenario": task.name,
        "task": {
            "version": VERSION,
            "actor": ACTOR,
            **task.target,
            "seed": "chatter-canonical",
            "setup": task.setup,
        },
        "provider": {
            "class": "external" if external_agent is not None else "ScriptedProvider",
            "model": None,
        },
        "usage": None,
        "cost_usd": None,
        "state": "setup",
        "postgres": {
            "name": name,
            "label": f"chatter.rollout={ident}",
            "id": None,
            "image": postgres_image,
        },
        "database": database,
        "processes": {},
        "primary": None,
        "grade": None,
        "cleanup": {"status": "pending", "errors": [], "residual": []},
        "fault": fault,
    }
    # All resource names are durable before the first provisioning call.
    save(path / "attempt.json", receipt)
    processes: dict[str, OwnedProcess] = {}
    env = environment()
    password = uuid.uuid4().hex
    env["POSTGRES_PASSWORD"] = password
    db_env: dict[str, str] | None = None
    app: OwnedProcess | None = None
    cancelled = False
    phase = "setup"
    known_stopped = False
    external_stopped = external_agent is None
    baseline: Message | None = None
    creation_confirmed = False

    def persist() -> None:
        save(path / "attempt.json", receipt)

    async def db(action: str, *extra: str) -> bytes:
        assert db_env is not None
        owned = await start_process(
            "db",
            sys.executable,
            "-m",
            "chatter_rollout.db",
            action,
            *extra,
            "--database",
            database,
            "--owner",
            ident,
            child_env=db_env,
        )
        assert owned.process.stdout is not None
        try:
            async with asyncio.timeout(verification_timeout):
                output = await read_capped(owned.process.stdout, 4 * 1024 * 1024)
                if await owned.process.wait() != 0:
                    raise RuntimeError("Trusted database operation failed")
                return output
        finally:
            await owned.stop()
            receipt["processes"]["db"]["stopped"] = True
            persist()

    async def start_process(
        role: str, *args: str, child_env: dict[str, str]
    ) -> OwnedProcess:
        receipt["processes"][role] = {"intent": True, "pid": None}
        persist()
        owned = await spawn(*args, env=child_env)
        processes[role] = owned
        receipt["processes"][role]["pid"] = owned.process.pid
        receipt["processes"][role]["start_time"] = (
            (await command("ps", "-p", str(owned.process.pid), "-o", "lstart="))
            .decode()
            .strip()
        )
        persist()
        return owned

    try:
        async with asyncio.timeout(setup_timeout):
            # Docker never pulls an image or attaches to a caller-owned database.
            created = await command(
                "docker",
                "create",
                "--pull",
                "never",
                "--name",
                name,
                "--label",
                f"chatter.rollout={ident}",
                "--env",
                "POSTGRES_PASSWORD",
                "--publish",
                "127.0.0.1::5432",
                "--tmpfs",
                "/var/lib/postgresql:rw,size=512m",
                "--memory",
                "768m",
                "--cpus",
                "1",
                "--pids-limit",
                "128",
                postgres_image,
                env=env,
                timeout=15,
            )
            receipt["postgres"]["id"] = created.decode().strip()
            creation_confirmed = True
            persist()
            await docker_command("start", name)
            details = json.loads(await docker_command("inspect", name))[0]
            port = int(details["NetworkSettings"]["Ports"]["5432/tcp"][0]["HostPort"])
            postgres_host = details["NetworkSettings"]["Networks"]["bridge"][
                "IPAddress"
            ]
            db_url = URL.create(
                "postgresql+psycopg",
                username="postgres",
                password=password,
                host="127.0.0.1",
                port=port,
                database=database,
            )
            db_env = {
                **environment(),
                "CHATTER_ADMIN_URL": db_url.set(database="postgres").render_as_string(
                    hide_password=False
                ),
                "CHATTER_WORLD_URL": db_url.render_as_string(hide_password=False),
            }
            while True:
                try:
                    await docker_command(
                        "exec",
                        name,
                        "pg_isready",
                        "-h",
                        "127.0.0.1",
                        "-U",
                        "postgres",
                        timeout=2,
                    )
                    break
                except IsolationError:
                    await asyncio.sleep(0.05)
            if fault == "setup_hold":
                (path / "setup-ready").touch()
                await asyncio.Event().wait()
            if fault == "setup":
                raise RuntimeError("Injected setup failure")
            await db("create")
            receipt["baseline_intent"] = True
            persist()
            if task.setup is not None:
                await db("setup", "--setup", task.setup)
            snapshot = json.loads(await db("snapshot"))
            if not isinstance(snapshot, dict):
                raise TypeError("Snapshot must be a JSON object")
            # The grader compares against the world the agent saw, setup included.
            snapshot["setup"] = task.setup
            baseline = snapshot
            save(path / "baseline.json", baseline)
            # Reserve an OS-assigned port. Bind failure fails this attempt, never kills a listener.
            with socket.socket() as reservation:
                reservation.bind(("127.0.0.1", 0))
                app_port = reservation.getsockname()[1]
            url = f"http://127.0.0.1:{app_port}"
            receipt["url"] = url
            persist()
            app_env = {
                **db_env,
                "CHATTER_DATABASE_URL": db_env["CHATTER_WORLD_URL"],
                "CHATTER_TEST_TOKEN": "xoxp-ana",
            }
            app = await start_process(
                "app",
                sys.executable,
                "-m",
                "chatter_rollout.app",
                "--owner",
                ident,
                "--port",
                str(app_port),
                "--frontend",
                str(frontend.resolve()),
                child_env=app_env,
            )
            async with httpx.AsyncClient(trust_env=False, timeout=1) as client:
                while True:
                    if app.process.returncode is not None:
                        raise RuntimeError("Owned app exited during readiness")
                    try:
                        response = await client.get(url + "/ui/bootstrap")
                        if (
                            response.status_code == 200
                            and response.json()["current_user_id"] == "U0000ANA"
                        ):
                            break
                    except (httpx.HTTPError, ValueError, KeyError):
                        pass
                    await asyncio.sleep(0.05)
            agent_url = url + "/"
            if mode == "mcp":
                # The MCP server calls this attempt's app, which adds Ana's
                # credential itself, so the server never holds a token.
                with socket.socket() as reservation:
                    reservation.bind(("127.0.0.1", 0))
                    mcp_port = reservation.getsockname()[1]
                agent_url = f"http://127.0.0.1:{mcp_port}/mcp"
                receipt["mcp_url"] = agent_url
                persist()
                mcp = await start_process(
                    "mcp",
                    sys.executable,
                    "-m",
                    "chatter.mcp_server",
                    "--api",
                    url,
                    "--port",
                    str(mcp_port),
                    "--owner",
                    ident,
                    child_env=environment(),
                )
                async with httpx.AsyncClient(trust_env=False, timeout=1) as client:
                    while True:
                        if mcp.process.returncode is not None:
                            raise RuntimeError(
                                "Owned MCP server exited during readiness"
                            )
                        try:
                            await client.get(agent_url)
                            break
                        except httpx.HTTPError:
                            await asyncio.sleep(0.05)
        phase = "execution"
        receipt["state"] = phase
        persist()
        if external_agent is not None:
            # Trusted host integrations own their agent cleanup; SQL grading stays here.
            async with asyncio.timeout(execution_timeout):
                await external_agent(agent_url, path / "agent")
        else:
            execution = await start_process(
                "execution",
                sys.executable,
                "-m",
                "chatter_rollout.execution",
                "--owner",
                ident,
                "--url",
                url + "/",
                "--artifacts",
                str(path / "agent"),
                "--fault",
                fault if fault in {"agent", "hold"} else "none",
                "--mode",
                mode,
                *(
                    [
                        "--image",
                        str(code_image),
                        "--container-prefix",
                        code_prefix,
                        "--postgres-host",
                        postgres_host,
                    ]
                    if mode == "browser_code"
                    else []
                ),
                child_env={
                    **environment(),
                    "CHATTER_ROLLOUT_READY": str(path / "execution-ready"),
                },
            )
            async with asyncio.timeout(execution_timeout):
                if await execution.process.wait() != 0:
                    raise RuntimeError("Agent subprocess failed")
        agent_summary = json.loads((path / "agent" / "summary.json").read_text())
        if external_agent is not None:
            if not isinstance(agent_summary, dict) or not isinstance(
                agent_summary.get("cleanup_errors"), list
            ):
                raise ValueError("External agent cleanup evidence is invalid")
            external_stopped = not agent_summary["cleanup_errors"]
        receipt["primary"] = {
            "outcome": "completed"
            if agent_summary["stop_reason"] in {"done", "finish"}
            else "agent_error",
            "stop_reason": agent_summary["stop_reason"],
            "error": agent_summary.get("error"),
        }
        receipt["provider"] = {
            "class": agent_summary.get("provider_class", receipt["provider"]["class"]),
            "model": agent_summary.get("model"),
        }
        receipt["compliance"] = {
            "status": "unverified" if external_agent is not None else "reviewed_script",
            "basis": "external agent"
            if external_agent is not None
            else "fixed UI-only scripted source",
            "not_enforced_by_confinement": mode == "browser_code",
        }
        receipt["usage"] = agent_summary.get("usage")
        receipt["cost_usd"] = agent_summary.get("cost_usd")
    except asyncio.CancelledError:
        cancelled = True
        receipt["primary"] = {"outcome": "cancelled", "phase": phase}
    except Exception as error:  # noqa: BLE001 - preserve primary before owned cleanup
        receipt["primary"] = {"outcome": f"{phase}_error", "type": type(error).__name__}
    finally:

        async def finalize() -> None:
            nonlocal known_stopped

            def durable() -> None:
                try:
                    persist()
                except OSError as error:
                    receipt.setdefault("evidence_errors", []).append(
                        type(error).__name__
                    )

            protected = (
                receipt.get("baseline_intent", False)
                or baseline is not None
                or "execution" in receipt["processes"]
                or phase == "execution"
            )
            final_captured = False
            receipt["state"] = "verification"
            known_stopped = False
            # We have stopped nothing yet, so a server that is gone has crashed.
            receipt["crashed_servers"] = [
                role
                for role in ("app", "mcp")
                if role in processes and processes[role].process.returncode is not None
            ]
            durable()
            # Attempt sandbox removal even if stopping the executor fails.
            stop_error: Exception | None = None
            if not external_stopped:
                # A failed callback is not proof that its independent agent stopped.
                stop_error = RuntimeError("External agent cleanup unconfirmed")
                receipt["cleanup"]["errors"].append(
                    {"resource": "external_agent", "type": "CleanupUnconfirmed"}
                )
            try:
                async with asyncio.timeout(verification_timeout):
                    if "execution" in processes:
                        await processes["execution"].stop()
                    # The MCP server writes only through the app; stop it first.
                    if "mcp" in processes:
                        await processes["mcp"].stop()
                    if "db" in processes:
                        await processes["db"].stop()
            except Exception as error:  # noqa: BLE001 - still remove the sandbox
                stop_error = error
            # Interrupted executors write their final diagnostics while stopping.
            if phase == "execution":
                try:
                    agent_summary = json.loads(
                        (path / "agent" / "summary.json").read_text()
                    )
                    receipt["cleanup"]["errors"].extend(
                        agent_summary.get("cleanup_errors", [])
                    )
                    receipt.setdefault("evidence_errors", []).extend(
                        agent_summary.get("evidence_errors", [])
                    )
                    if agent_summary.get("final_evidence_error") is not None:
                        receipt["evidence_errors"].append(
                            agent_summary["final_evidence_error"]
                        )
                except (OSError, ValueError, TypeError, AttributeError) as error:
                    receipt.setdefault("evidence_errors", []).append(
                        type(error).__name__
                    )
            sandbox_errors: list[Message] = []
            if mode == "browser_code":
                try:
                    async with asyncio.timeout(cleanup_timeout):
                        if (
                            "execution" in receipt["processes"]
                            or (external_agent is not None and phase == "execution")
                            or (path / "code-sandbox.json").exists()
                        ):
                            sandbox_errors = await recover_sandbox(
                                path / "code-sandbox.json", code_prefix, str(code_image)
                            )
                except Exception as error:  # noqa: BLE001 - retain uncertain sandbox
                    sandbox_errors = [
                        {"resource": code_prefix, "type": type(error).__name__}
                    ]
                receipt["cleanup"]["errors"].extend(sandbox_errors)
                receipt["cleanup"]["code_residual"] = (
                    [code_prefix] if sandbox_errors else []
                )
            try:
                async with asyncio.timeout(verification_timeout):
                    if stop_error is not None:
                        raise stop_error
                    if sandbox_errors:
                        raise RuntimeError("Sandbox cleanup uncertain")
                    if app is None:
                        known_stopped = all(
                            process.stopped for process in processes.values()
                        )
                    if app is not None:
                        forced = await app.stop()
                        known_stopped = not forced
                    if known_stopped and baseline is not None:
                        final = json.loads(await db("snapshot"))
                        if not isinstance(final, dict):
                            raise TypeError("Snapshot must be a JSON object")
                        save(path / "final-state.json", final)
                        final_captured = True
                        checked = grade(scenario, baseline, final)
                        receipt["verification"] = {
                            "grade": checked,
                            "source": "independent_sql",
                        }
                        receipt["grade"] = checked
            except Exception as error:  # noqa: BLE001 - unknown state is not a failing grade
                if mode == "browser_code" and "code_residual" not in receipt["cleanup"]:
                    receipt["cleanup"]["code_residual"] = [code_prefix]
                    receipt["cleanup"]["errors"].append(
                        {"resource": code_prefix, "type": type(error).__name__}
                    )
                receipt["verification"] = {"error": type(error).__name__, "grade": None}
            receipt["writes_stopped"] = known_stopped
            # Attempt evidence persistence before destructive cleanup, even on disk failure.
            durable()
            errors: list[Message] = receipt["cleanup"]["errors"]
            try:
                async with asyncio.timeout(cleanup_timeout / 2):
                    for role, process in reversed(list(processes.items())):
                        try:
                            await process.stop()
                        except Exception as error:  # noqa: BLE001 - each resource gets a cleanup attempt
                            errors.append(
                                {"resource": role, "type": type(error).__name__}
                            )
            except TimeoutError:
                errors.append({"resource": "processes", "type": "TimeoutError"})
            retain_postgres = protected and not (known_stopped and final_captured)
            if retain_postgres:
                reason = (
                    "writes not confirmed stopped"
                    if not known_stopped
                    else "final-state.json not durably captured"
                )
                errors.append(
                    {
                        "resource": receipt["postgres"]["id"] or name,
                        "type": "RetainedForDiagnostics",
                        "reason": reason,
                    }
                )
                receipt["cleanup"]["residual"] = [receipt["postgres"]["id"] or name]
                receipt["cleanup"]["retention_reason"] = reason
            if db_env is not None and not retain_postgres:
                try:
                    async with asyncio.timeout(cleanup_timeout / 4):
                        await db("drop")
                except Exception as error:  # noqa: BLE001 - removal must still run
                    errors.append({"resource": database, "type": type(error).__name__})
            if not retain_postgres:
                try:
                    async with asyncio.timeout(cleanup_timeout / 4):
                        # Exact names AND labels AND immutable IDs, never wildcard deletion.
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
                        if ids:
                            details = json.loads(await docker_command("inspect", *ids))[
                                0
                            ]
                            expected_id = receipt["postgres"]["id"]
                            if (
                                details["Name"] != "/" + name
                                or details["Config"]["Labels"].get("chatter.rollout")
                                != ident
                                or details["Image"] != postgres_image
                                or (
                                    expected_id is not None
                                    and details["Id"] != expected_id
                                )
                            ):
                                raise RuntimeError(
                                    "Resource identity mismatch; operator attention required"
                                )
                            if fault == "cleanup":
                                raise RuntimeError("Injected cleanup failure")
                            await docker_command(
                                "rm", "--force", "--volumes", details["Id"]
                            )
                        remaining = (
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
                        receipt["cleanup"]["residual"] = remaining
                        receipt["cleanup"]["database_absent"] = (
                            not remaining if creation_confirmed else None
                        )
                        if not creation_confirmed:
                            errors.append(
                                {"resource": name, "type": "CreationOutcomeUnknown"}
                            )
                            receipt["cleanup"]["residual"] = remaining or [name]
                except Exception as error:  # noqa: BLE001 - retain exact residual identity
                    errors.append({"resource": name, "type": type(error).__name__})
                    receipt["cleanup"]["residual"] = [receipt["postgres"]["id"] or name]
            receipt["cleanup"]["status"] = (
                "failed" if errors or receipt["cleanup"]["residual"] else "complete"
            )
            receipt["state"] = "terminal"
            durable()

        finalizer = asyncio.create_task(finalize())
        while True:
            try:
                await asyncio.shield(finalizer)
                break
            except asyncio.CancelledError:
                cancelled = True
        if cancelled:
            raise asyncio.CancelledError
    return {**receipt, "artifacts": str(path)}
