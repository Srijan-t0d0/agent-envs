"""One agent attempt at one task, from an empty folder to a grade.

The order at the end is what makes the grade trustworthy: stop the agent, save the
final state, grade it, and only then delete the world. Every step runs even when an
earlier one failed, and a state that is not known is never graded as a failure.
"""

import asyncio
import json
import os
import re
import sys
import uuid
from contextlib import AbstractAsyncContextManager, nullcontext
from dataclasses import asdict, dataclass
from pathlib import Path

from harness.evidence import save
from harness.model_client import SERVICES
from harness.model_server import server_key
from harness.sandbox import recover_sandbox
from rollout_engine.evidence.progress import Event, record_progress
from rollout_engine.evidence.resources import resources_recorded
from rollout_engine.evidence.steps import Step, step_timed
from rollout_engine.evidence.store import EvidenceStore
from rollout_engine.evidence.upload import folder_kept_uploaded
from rollout_engine.open_world import open_world, remove_world
from rollout_engine.processes import Processes, environment, uninterrupted
from rollout_engine.receipt import Message, Receipt, State
from rollout_engine.settings import AgentSettings, ClusterSettings
from rollout_engine.task import load_task
from rollout_engine.world import AgentContainerLost, project_name

SAVE_SECONDS = 180
DELETE_SECONDS = 120


@dataclass(frozen=True, kw_only=True)
class AttemptOptions:
    root: Path
    task: Path
    agent: AgentSettings
    attempt_id: str | None = None
    cluster: ClusterSettings | None = None  # without one, Docker on this machine
    evidence_store: EvidenceStore | None = None  # without one, only the folder

    def __post_init__(self) -> None:
        if self.attempt_id is not None and not re.fullmatch(
            r"[0-9a-f]{32}", self.attempt_id
        ):
            raise ValueError("Invalid attempt ID")
        if self.cluster is not None:
            self.cluster.check_agent(self.agent)


class Attempt:
    def __init__(self, options: AttemptOptions) -> None:
        self.agent = options.agent
        self.cluster = options.cluster
        self.evidence_store = options.evidence_store
        self.task = load_task(options.task)
        self.ident = options.attempt_id or uuid.uuid4().hex
        self.path = (options.root / self.ident).resolve()
        self.sandbox = f"rollout-{self.ident}-code"
        self.receipt = Receipt(
            self.path / "attempt.json",
            {
                "attempt_id": self.ident,
                "task": self.task.name,
                "agent": self.agent.kind,
                "project": project_name(self.ident),
                "sandbox": self.sandbox if self.agent.kind == "browser_code" else None,
                "processes": {},
                "primary": None,
                "grade": None,
                "usage": None,
                "cost_usd": None,
                "writes_stopped": False,
                "cleanup": {"status": "pending", "errors": [], "residual": []},
            },
        )
        self.processes = Processes(self.receipt)
        self.world = open_world(self.ident, self.task, self.path, self.cluster)

    def reserve(self) -> None:
        """Make the folder and write down every name before creating anything."""
        self.path.mkdir(parents=True, exist_ok=False)
        self.path.chmod(0o700)
        save(
            self.path / "settings.json",
            {
                "attempt_id": self.ident,
                "task": str(self.task.path),
                "agent": asdict(self.agent),
                "cluster": self.cluster and asdict(self.cluster),
            },
        )
        self.receipt.save()
        self._record_progress(Event.START)

    def _record_progress(self, event: Event) -> None:
        try:
            record_progress(self.path, event)
        except OSError as error:
            self.receipt.add_evidence_errors(type(error).__name__)

    def kept_uploaded(self) -> AbstractAsyncContextManager[None]:
        if self.evidence_store is None:
            return nullcontext()
        return folder_kept_uploaded(
            self.evidence_store, self.ident, self.path, self._record_upload_failure
        )

    def _record_upload_failure(self, error: Exception) -> None:
        """The files are still here, so the grade stays valid."""
        self.receipt["upload_error"] = type(error).__name__
        self.receipt.try_save()

    async def set_up(self) -> None:
        self._record_progress(Event.ENVIRONMENT_START)
        await self.world.start(self.processes)

    async def run_agent(self) -> None:
        self.receipt.move_to(State.EXECUTION)
        env = environment()
        if self.agent.model is not None:
            name = SERVICES[self.agent.provider].key_name
            env[name] = os.environ[name]
        if self.agent.model_server is not None:
            env |= server_key()
        self._record_progress(Event.AGENT_START)
        try:
            async with resources_recorded(self.world, self.path / "resources.jsonl"):
                await self.processes.run(
                    *("agent", sys.executable, "-m", "rollout_engine.agent"),
                    str(self.path),
                    env=env,
                    timeout=self.task.agent_timeout,
                )
        finally:
            self._record_progress(Event.AGENT_END)
        outcome = json.loads((self.path / "agent" / "outcome.json").read_text())
        self.receipt["primary"] = {
            "outcome": outcome["outcome"],
            "stop_reason": outcome["stop_reason"],
            "error": outcome["error"],
        }
        self.receipt["usage"] = outcome["usage"]
        self.receipt["cost_usd"] = outcome["cost_usd"]

    def record_cancelled(self) -> None:
        self.receipt["primary"] = {"outcome": "cancelled", "phase": self.receipt.state}

    def record_failure(self, error: Exception) -> None:
        self.receipt["primary"] = {
            "outcome": f"{self.receipt.state}_error",
            "type": type(error).__name__,
            "message": str(error)[:500],
        }

    async def finish(self) -> None:
        """Stop, save, grade, delete."""
        agent_ran = self.receipt.state is State.EXECUTION
        self.receipt.move_to(State.VERIFICATION)
        self.receipt.try_save()
        await self._stop_agent()
        if agent_ran and self.receipt["writes_stopped"]:
            await self._grade()
        self.receipt.try_save()  # the grade is kept even if deleting goes wrong
        await self._delete()
        cleanup = self.receipt["cleanup"]
        failed = cleanup["errors"] or cleanup["residual"]
        cleanup["status"] = "failed" if failed else "complete"
        self._record_progress(Event.END)
        self.receipt.move_to(State.TERMINAL)
        self.receipt.try_save()

    async def _stop_agent(self) -> None:
        """Afterwards nothing outside the task's containers acts for the agent."""
        try:
            with step_timed(self.path, Step.STOP_AGENT):
                await self.processes.stop("agent")
                errors = await self._remove_sandbox()
            self.receipt["cleanup"]["errors"].extend(errors)
            self.receipt["writes_stopped"] = not errors
        except Exception as error:  # noqa: BLE001 - an agent that may still run is not graded
            self.receipt.add_cleanup_error("agent", type(error).__name__)

    async def _remove_sandbox(self) -> list[Message]:
        """Remove the microVM of an agent that has one; return what went wrong."""
        journal = self.path / "code-sandbox.json"
        if not self.receipt["sandbox"] or not journal.exists():
            return []
        async with asyncio.timeout(DELETE_SECONDS):
            return await recover_sandbox(journal, self.sandbox, str(self.agent.image))

    async def _grade(self) -> None:
        """Grade only what was saved after the agent stopped; otherwise leave it unknown."""
        self._record_progress(Event.VERIFICATION_START)
        try:
            with step_timed(self.path, Step.SAVE_STATE):
                async with asyncio.timeout(SAVE_SECONDS):
                    problems = await self.world.save_final_state()
            with step_timed(self.path, Step.RUN_GRADER):
                reward, reason = await self.world.grade(self.processes)
            self.receipt["reward"] = reward
            self.receipt["grade"] = None if reward is None else reward == 1
            self.receipt["verification"] = {"reason": reason, "problems": problems}
        except Exception as error:  # noqa: BLE001 - an unknown state is not a failing grade
            if isinstance(error, AgentContainerLost):
                self._blame_the_world()
            self.receipt["verification"] = {
                "reason": f"{type(error).__name__}: {error}"[:500]
            }
        if self.receipt["grade"] is None:
            try:
                await self.world.save_logs()
            except Exception as error:  # noqa: BLE001 - they only help to find the reason
                self.receipt.add_evidence_errors(type(error).__name__)

    def _blame_the_world(self) -> None:
        """The agent's program failed only because its container was gone."""
        primary = self.receipt["primary"]
        if primary["outcome"] != "cancelled":
            self.receipt["primary"] = {
                **primary,
                "outcome": "verification_error",
                "agent_outcome": primary["outcome"],
            }

    async def _delete(self) -> None:
        try:
            with step_timed(self.path, Step.DELETE_WORLD):
                async with asyncio.timeout(DELETE_SECONDS):
                    residual = await remove_world(self.ident, self.cluster)
            self.receipt["cleanup"]["residual"] = residual
        except Exception as error:  # noqa: BLE001 - name what may still be there
            self.receipt.add_cleanup_error(
                self.receipt["project"], type(error).__name__
            )


async def run_attempt(options: AttemptOptions) -> Message:
    """Run one attempt and return its receipt. Cancelling still cleans up first."""
    attempt = Attempt(options)
    attempt.reserve()
    async with attempt.kept_uploaded():
        await _run_to_end(attempt)
    return {**attempt.receipt.fields, "artifacts": str(attempt.path)}


async def _run_to_end(attempt: Attempt) -> None:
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
