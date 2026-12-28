"""One agent attempt in its own Chatter world, from an empty folder to a grade.

The order at the end is what makes the grade trustworthy: stop everything that
can write, save the final state, grade it, and only then delete the world. If
writes may still happen or the state was not saved, the database is kept.
"""

import asyncio
import json
import socket
import uuid
from collections.abc import Callable
from pathlib import Path

import httpx

from chatter_rollout.database import LABEL, Database
from chatter_rollout.options import AttemptOptions
from chatter_rollout.processes import (
    OwnedProcess,
    Processes,
    environment,
    uninterrupted,
)
from chatter_rollout.receipt import Message, Receipt, State
from chatter_rollout.scenario import ACTOR, SCENARIOS, VERSION
from harness.evidence import save
from harness.sandbox import recover_sandbox

SERVERS = ("app", "mcp")


def grade(scenario: str, baseline: Message, final: Message | None) -> bool | None:
    return SCENARIOS[scenario].grade(baseline, final)


def free_port() -> int:
    """If another program takes the port first, this attempt fails; nothing is killed."""
    with socket.socket() as reservation:
        reservation.bind(("127.0.0.1", 0))
        port: int = reservation.getsockname()[1]
        return port


async def wait_for_server(
    server: OwnedProcess, url: str, is_ready: Callable[[httpx.Response], bool]
) -> None:
    async with httpx.AsyncClient(trust_env=False, timeout=1) as client:
        while True:
            if server.process.returncode is not None:
                raise RuntimeError("Owned server exited during readiness")
            try:
                if is_ready(await client.get(url)):
                    return
            except (httpx.HTTPError, ValueError, KeyError):
                pass
            await asyncio.sleep(0.05)


def signed_in_as_ana(response: httpx.Response) -> bool:
    return (
        response.status_code == 200 and response.json()["current_user_id"] == "U0000ANA"
    )


def new_receipt_fields(options: AttemptOptions, ident: str) -> Message:
    task = SCENARIOS[options.scenario]
    sandbox = f"rollout-{ident}-code"
    return {
        "attempt_id": ident,
        "agent_mode": options.mode,
        "code_resources": {
            "prefix": sandbox,
            "backend": "docker_sandbox",
            "journal": "code-sandbox.json",
            "names": [
                f"{sandbox}-{role}"
                for role in ("gateway", "worker", "capture", "canary", "peer")
            ],
            "image": options.code_image,
        }
        if options.mode == "browser_code"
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
            "class": "external" if options.external_agent else "ScriptedProvider",
            "model": None,
        },
        "usage": None,
        "cost_usd": None,
        "postgres": {
            "name": f"chatter-rollout-{ident}-postgres",
            "label": f"{LABEL}={ident}",
            "id": None,
            "image": options.postgres_image,
        },
        "database": f"chatter_world_{ident}",
        "processes": {},
        "primary": None,
        "grade": None,
        "cleanup": {"status": "pending", "errors": [], "residual": []},
        "fault": options.fault,
    }


class Attempt:
    def __init__(self, options: AttemptOptions) -> None:
        self.options = options
        self.ident = options.attempt_id or uuid.uuid4().hex
        self.task = SCENARIOS[options.scenario]
        self.path = options.root / self.ident
        self.sandbox = f"rollout-{self.ident}-code"
        self.receipt = Receipt(
            self.path / "attempt.json", new_receipt_fields(options, self.ident)
        )
        self.processes = Processes(self.receipt)
        self.database = Database(
            self.receipt,
            self.processes,
            options.postgres_image,
            options.verification_timeout,
        )
        self.baseline: Message | None = None
        self.app_url = ""
        self.agent_url = ""
        # An agent run by someone else counts as running until its summary says not.
        self.agent_stopped = options.external_agent is None
        self.writes_stopped = False
        self.final_state_saved = False

    def reserve(self) -> None:
        """Make the folder and write down every name before creating anything."""
        if not (self.options.frontend / "index.html").is_file():
            raise ValueError("Build the frontend into an owned directory first")
        self.path.mkdir(parents=True, exist_ok=False)
        self.path.chmod(0o700)
        self.receipt.save()

    # Setup

    async def set_up(self) -> None:
        async with asyncio.timeout(self.options.setup_timeout):
            await self.database.start()
            await self._inject_setup_fault()
            await self._fill_world()
            await self._start_chatter()
            if self.options.mode == "mcp":
                await self._start_tools_server()

    async def _inject_setup_fault(self) -> None:
        if self.options.fault == "setup_hold":
            (self.path / "setup-ready").touch()
            await asyncio.Event().wait()
        if self.options.fault == "setup":
            raise RuntimeError("Injected setup failure")

    async def _fill_world(self) -> None:
        await self.database.create_world()
        self.receipt["baseline_intent"] = True
        self.receipt.save()
        if self.task.setup is not None:
            await self.database.apply_setup(self.task.setup)
        # The grader compares against the world the agent saw, setup included.
        self.baseline = {
            **await self.database.snapshot(),
            "setup": self.task.setup,
        }
        save(self.path / "baseline.json", self.baseline)

    async def _start_chatter(self) -> None:
        assert self.database.env is not None
        port = free_port()
        self.app_url = f"http://127.0.0.1:{port}"
        self.agent_url = f"{self.app_url}/"
        self.receipt["url"] = self.app_url
        self.receipt.save()
        app = await self.processes.start(
            "app",
            "chatter_rollout.app",
            "--port",
            str(port),
            "--frontend",
            str(self.options.frontend.resolve()),
            env={
                **self.database.env,
                "CHATTER_DATABASE_URL": self.database.env["CHATTER_WORLD_URL"],
                "CHATTER_TEST_TOKEN": "xoxp-ana",
            },
        )
        await wait_for_server(app, f"{self.app_url}/ui/bootstrap", signed_in_as_ana)

    async def _start_tools_server(self) -> None:
        # It calls this attempt's app, which adds Ana's credential itself, so the
        # MCP server never holds a token.
        port = free_port()
        self.agent_url = f"http://127.0.0.1:{port}/mcp"
        self.receipt["mcp_url"] = self.agent_url
        self.receipt.save()
        server = await self.processes.start(
            "mcp",
            "chatter.mcp_server",
            "--api",
            self.app_url,
            "--port",
            str(port),
            env=environment(),
        )
        await wait_for_server(server, self.agent_url, lambda response: True)

    # Execution

    async def run_agent(self) -> None:
        self.receipt.move_to(State.EXECUTION)
        self.receipt.save()
        agent = self.options.external_agent or self._scripted_agent
        async with asyncio.timeout(self.options.agent_timeout):
            await agent(self.agent_url, self.path / "agent")
        self._record_agent(self._agent_summary())

    async def _scripted_agent(self, url: str, artifacts: Path) -> None:
        fault = self.options.fault
        args = [
            *("--url", url),
            *("--artifacts", str(artifacts)),
            *("--fault", fault if fault in {"agent", "hold"} else "none"),
            *("--mode", self.options.mode),
        ]
        if self.options.mode == "browser_code":
            args += [
                *("--image", str(self.options.code_image)),
                *("--container-prefix", self.sandbox),
                *("--postgres-host", self.database.host),
            ]
        execution = await self.processes.start(
            "execution",
            "chatter_rollout.execution",
            *args,
            env={
                **environment(),
                "CHATTER_ROLLOUT_READY": str(self.path / "execution-ready"),
            },
        )
        if await execution.process.wait() != 0:
            raise RuntimeError("Agent subprocess failed")

    def _agent_summary(self) -> Message:
        summary = json.loads((self.path / "agent" / "summary.json").read_text())
        if not isinstance(summary, dict):
            raise TypeError("Agent summary must be a JSON object")
        return summary

    def _record_agent(self, summary: Message) -> None:
        external = self.options.external_agent is not None
        if external:
            errors = summary.get("cleanup_errors")
            if not isinstance(errors, list):
                raise ValueError("External agent cleanup evidence is invalid")
            self.agent_stopped = not errors
        finished = summary["stop_reason"] in {"done", "finish"}
        self.receipt["primary"] = {
            "outcome": "completed" if finished else "agent_error",
            "stop_reason": summary["stop_reason"],
            "error": summary.get("error"),
        }
        self.receipt["provider"] = {
            "class": summary.get("provider_class", self.receipt["provider"]["class"]),
            "model": summary.get("model"),
        }
        self.receipt["compliance"] = {
            "status": "unverified" if external else "reviewed_script",
            "basis": "external agent" if external else "fixed UI-only scripted source",
            "not_enforced_by_confinement": self.options.mode == "browser_code",
        }
        self.receipt["usage"] = summary.get("usage")
        self.receipt["cost_usd"] = summary.get("cost_usd")

    def record_cancelled(self) -> None:
        self.receipt["primary"] = {
            "outcome": "cancelled",
            "phase": self.receipt.state,
        }

    def record_failure(self, error: Exception) -> None:
        self.receipt["primary"] = {
            "outcome": f"{self.receipt.state}_error",
            "type": type(error).__name__,
        }

    # Verification and cleanup

    async def finish(self) -> None:
        """Stop, save, grade, delete. Every step runs even when an earlier one failed."""
        agent_ran = self.receipt.state is State.EXECUTION
        self.receipt.move_to(State.VERIFICATION)
        # We have stopped nothing yet, so a server that is gone has crashed.
        self.receipt["crashed_servers"] = self.processes.exited(*SERVERS)
        self.receipt.try_save()
        agent_error = await self._stop_agent()
        # An interrupted agent writes its last diagnostics while it stops.
        if agent_ran:
            self._record_agent_errors()
        sandbox_removed = await self._remove_sandbox(agent_ran)
        await self._grade_final_state(agent_error, sandbox_removed)
        self.receipt["writes_stopped"] = self.writes_stopped
        # Save the grade before deleting anything.
        self.receipt.try_save()
        await self._stop_processes()
        if self._must_keep_database(agent_ran):
            self._keep_database()
        else:
            await self._delete_database()
        cleanup = self.receipt["cleanup"]
        failed = cleanup["errors"] or cleanup["residual"]
        cleanup["status"] = "failed" if failed else "complete"
        self.receipt.move_to(State.TERMINAL)
        self.receipt.try_save()

    async def _stop_agent(self) -> Exception | None:
        """Stop everything that acts for the agent; return why that is uncertain."""
        uncertain: Exception | None = None
        if not self.agent_stopped:
            # A failed callback is not proof that its independent agent stopped.
            uncertain = RuntimeError("External agent cleanup unconfirmed")
            self.receipt.add_cleanup_error("external_agent", "CleanupUnconfirmed")
        try:
            async with asyncio.timeout(self.options.verification_timeout):
                # The MCP server writes only through the app, which stops later.
                await self.processes.stop("execution", "mcp", "db")
        except Exception as error:  # noqa: BLE001 - still remove the sandbox
            uncertain = error
        return uncertain

    def _record_agent_errors(self) -> None:
        try:
            summary = self._agent_summary()
            self.receipt["cleanup"]["errors"].extend(summary.get("cleanup_errors", []))
            self.receipt.add_evidence_errors(*summary.get("evidence_errors", []))
            if summary.get("final_evidence_error") is not None:
                self.receipt.add_evidence_errors(summary["final_evidence_error"])
        except (OSError, ValueError, TypeError) as error:
            self.receipt.add_evidence_errors(type(error).__name__)

    async def _remove_sandbox(self, agent_ran: bool) -> bool:
        """Return whether the browser-code sandbox, if there was one, is gone."""
        if self.options.mode != "browser_code":
            return True
        journal = self.path / "code-sandbox.json"
        errors: list[Message] = []
        try:
            async with asyncio.timeout(self.options.cleanup_timeout):
                if agent_ran or journal.exists():
                    errors = await recover_sandbox(
                        journal, self.sandbox, str(self.options.code_image)
                    )
        except Exception as error:  # noqa: BLE001 - keep a sandbox we are unsure of
            errors = [{"resource": self.sandbox, "type": type(error).__name__}]
        cleanup = self.receipt["cleanup"]
        cleanup["errors"].extend(errors)
        cleanup["code_residual"] = [self.sandbox] if errors else []
        return not errors

    async def _grade_final_state(
        self, agent_error: Exception | None, sandbox_removed: bool
    ) -> None:
        """Grade only a world that nothing can still change; otherwise leave it unknown."""
        try:
            async with asyncio.timeout(self.options.verification_timeout):
                if agent_error is not None:
                    raise agent_error
                if not sandbox_removed:
                    raise RuntimeError("Sandbox cleanup uncertain")
                app = self.processes.by_role.get("app")
                if app is None:
                    self.writes_stopped = self.processes.all_stopped()
                else:
                    was_killed = await app.stop()
                    self.writes_stopped = not was_killed
                if not self.writes_stopped or self.baseline is None:
                    return
                final = await self.database.snapshot()
                save(self.path / "final-state.json", final)
                self.final_state_saved = True
                result = grade(self.options.scenario, self.baseline, final)
                self.receipt["grade"] = result
                self.receipt["verification"] = {
                    "grade": result,
                    "source": "independent_sql",
                }
        except Exception as error:  # noqa: BLE001 - an unknown state is not a failing grade
            self.receipt["verification"] = {
                "error": type(error).__name__,
                "grade": None,
            }

    async def _stop_processes(self) -> None:
        try:
            async with asyncio.timeout(self.options.cleanup_timeout / 2):
                await self.processes.stop_all()
        except TimeoutError:
            self.receipt.add_cleanup_error("processes", "TimeoutError")

    def _must_keep_database(self, agent_ran: bool) -> bool:
        """A world that was in use is evidence until its final state is saved."""
        was_used = agent_ran or self.receipt.fields.get("baseline_intent", False)
        return was_used and not (self.writes_stopped and self.final_state_saved)

    def _keep_database(self) -> None:
        reason = (
            "final-state.json not durably captured"
            if self.writes_stopped
            else "writes not confirmed stopped"
        )
        self.receipt.add_cleanup_error(
            self.database.identity, "RetainedForDiagnostics", reason=reason
        )
        self.receipt["cleanup"]["residual"] = [self.database.identity]
        self.receipt["cleanup"]["retention_reason"] = reason

    async def _delete_database(self) -> None:
        database, cleanup = self.database, self.receipt["cleanup"]
        limit = self.options.cleanup_timeout / 4
        if database.env is not None:
            try:
                async with asyncio.timeout(limit):
                    await database.drop_world()
            except Exception as error:  # noqa: BLE001 - still remove the container
                self.receipt.add_cleanup_error(database.name, type(error).__name__)
        try:
            async with asyncio.timeout(limit):
                remaining = await database.remove_container(
                    fail=self.options.fault == "cleanup"
                )
        except Exception as error:  # noqa: BLE001 - name what may still be there
            self.receipt.add_cleanup_error(database.container, type(error).__name__)
            cleanup["residual"] = [database.identity]
            return
        cleanup["residual"] = remaining
        if database.container_id is not None:
            cleanup["database_absent"] = not remaining
        else:
            # Docker never confirmed the creation, so finding nothing proves nothing.
            cleanup["database_absent"] = None
            cleanup["residual"] = remaining or [database.container]
            self.receipt.add_cleanup_error(database.container, "CreationOutcomeUnknown")


async def run_attempt(options: AttemptOptions) -> Message:
    """Run one attempt and return its receipt. Cancelling still cleans up first."""
    attempt = Attempt(options)
    attempt.reserve()
    cancelled = False
    try:
        await attempt.set_up()
        await attempt.run_agent()
    except asyncio.CancelledError:
        cancelled = True
        attempt.record_cancelled()
    except Exception as error:  # noqa: BLE001 - recorded, and the world is still cleaned up
        attempt.record_failure(error)
    finally:
        _, cancelled_again = await uninterrupted(attempt.finish())
    if cancelled or cancelled_again:
        raise asyncio.CancelledError
    return {**attempt.receipt.fields, "artifacts": str(attempt.path)}
