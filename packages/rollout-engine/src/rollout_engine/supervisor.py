"""One exclusive local supervisor; SQLite transactions never span execution."""

import asyncio
import fcntl
import json
import os
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from rollout_engine.attempt import AttemptOptions, run_attempt
from rollout_engine.cluster import ClusterReader
from rollout_engine.evidence.monitor import monitored
from rollout_engine.evidence.store import EvidenceStore
from rollout_engine.queue import Queue
from rollout_engine.recovery import recover_attempt
from rollout_engine.settings import AgentSettings, ClusterSettings, Prices

Message = dict[str, Any]

# This machine carries every container with Docker, but only the agents with a cluster.
MAX_RUNNING_DOCKER = 16
MAX_RUNNING_CLUSTER = 200
POLL_SECONDS = 1
# Each start asks the cluster for a namespace, its rules and its pods.
CLUSTER_STARTS_PER_SECOND = 3
# Removing a world is mostly waiting, but each one also asks the cluster or Docker for work.
MAX_RECOVERING = 20


def interrupted_result(stopped: bool) -> Message:
    return {
        "primary": {"outcome": "interrupted"},
        "grade": None,
        "writes_stopped": stopped,
        "cleanup": {"status": "complete" if stopped else "failed", "errors": []},
    }


class SupervisorLock:
    def __init__(self, root: Path) -> None:
        root.mkdir(parents=True, exist_ok=True)
        self.fd = os.open(
            root / "supervisor.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600
        )
        try:
            fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(self.fd)
            raise RuntimeError(
                "This queue/runtime root already has a supervisor"
            ) from None

    def close(self) -> None:
        fcntl.flock(self.fd, fcntl.LOCK_UN)
        os.close(self.fd)


async def run_claimed(
    root: Path,
    row: Message,
    cluster: ClusterSettings | None,
    evidence_store: EvidenceStore | None,
) -> Message:
    """Run one claimed attempt and always return a result, so that no claim is lost."""
    try:
        return await run_attempt(
            AttemptOptions(
                root=root / "artifacts",
                task=Path(row["task"]),
                agent=AgentSettings.read(row["agent"]),
                attempt_id=row["id"],
                cluster=cluster,
                evidence_store=evidence_store,
            )
        )
    except asyncio.CancelledError:
        path = root / "artifacts" / row["id"] / "attempt.json"
        if path.exists():
            saved: Message = json.loads(path.read_text())
            return saved
        return interrupted_result(True)
    except Exception as error:  # noqa: BLE001 - a worker failure must not lose its claim
        return {
            "primary": {"outcome": "setup_error", "type": type(error).__name__},
            "grade": None,
            "writes_stopped": False,
            "cleanup": {
                "status": "failed",
                "errors": [{"type": type(error).__name__}],
            },
        }


@dataclass(frozen=True)
class RunningAttempt:
    ident: str
    token: str
    execution: asyncio.Task[Message]


class Controller:
    """Decides what runs next. The queue file holds every fact that must survive."""

    def __init__(
        self,
        queue: Queue,
        max_running: int,
        max_stuck: int,
        stop: asyncio.Event,
        cluster: ClusterSettings | None,
        evidence_store: EvidenceStore | None,
    ) -> None:
        self.queue = queue
        self.max_running = max_running
        self.max_stuck = max_stuck
        self.stop = stop
        self.cluster = cluster
        self.evidence_store = evidence_store
        self.owner = uuid.uuid4().hex
        self.running: list[RunningAttempt] = []
        self.stuck_count = 0
        self.start_gap = 0 if cluster is None else 1 / CLUSTER_STARTS_PER_SECOND
        self.next_start = 0.0

    @property
    def stopping(self) -> bool:
        return self.stuck_count > self.max_stuck or self.stop.is_set()

    @property
    def has_room(self) -> bool:
        """A stuck attempt may still hold its world, so it takes a place too."""
        return len(self.running) + self.stuck_count < self.max_running

    async def run(self) -> None:
        await self.recover_lost_attempts()
        self.check_queued_agents()
        try:
            while True:
                self.record_finished()
                self.claim_attempts()
                self.cancel_unwanted()
                if self.is_done():
                    break
                await self.wait_for_change()
        finally:
            await self.stop_running()

    async def recover_lost_attempts(self) -> None:
        """Clean up what an engine that was killed left behind."""
        self.stuck_count = self.queue.count("needs_attention")
        if self.stuck_count > self.max_stuck:
            raise RuntimeError("Unresolved resources require explicit reconciliation")
        places = asyncio.Semaphore(MAX_RECOVERING)

        async def recover(row: Message) -> None:
            async with places:
                result = await recover_attempt(self.queue.root, row)
            self.queue.interrupt(row["id"], row["token"], result)

        # One that gets stuck does not keep the others from being cleaned up.
        async with asyncio.TaskGroup() as group:
            for row in self.queue.running():
                group.create_task(recover(row))
        self.stuck_count = self.queue.count("needs_attention")
        if self.stuck_count > self.max_stuck:
            raise RuntimeError(
                "Recovery needs operator attention; no replacement work started"
            )

    def check_queued_agents(self) -> None:
        if self.cluster is None:
            return
        for agent in self.queue.queued_agents():
            self.cluster.check_agent(AgentSettings.read(agent))

    def record_finished(self) -> None:
        finished = [item for item in self.running if item.execution.done()]
        self.running = [item for item in self.running if item not in finished]
        for item in finished:
            try:
                result = item.execution.result()
            except asyncio.CancelledError:
                result = interrupted_result(True)
            record = self.queue.interrupt if self.stopping else self.queue.finish
            record(item.ident, item.token, result)
        # Ask the queue: a cancelled attempt can be stuck even after a clean result.
        self.stuck_count = self.queue.count("needs_attention")

    def claim_attempts(self) -> None:
        while not self.stopping and self.has_room:
            if time.monotonic() < self.next_start:
                return
            row = self.queue.claim(self.owner, self.max_stuck)
            if row is None:
                return
            execution = asyncio.create_task(
                run_claimed(self.queue.root, row, self.cluster, self.evidence_store)
            )
            self.running.append(RunningAttempt(row["id"], row["token"], execution))
            self.next_start = time.monotonic() + self.start_gap

    def cancel_unwanted(self) -> None:
        to_cancel = self.queue.running_to_cancel()
        for item in self.running:
            unwanted = self.stopping or item.ident in to_cancel
            if unwanted and not item.execution.cancelling():
                item.execution.cancel()

    def is_done(self) -> bool:
        if self.running:
            return False
        return self.stopping or self.queue.count("queued") == 0

    async def wait_for_change(self) -> None:
        """Return when an attempt ends, or in time to notice a cancel or a stop."""
        if self.running:
            await asyncio.wait(
                [item.execution for item in self.running],
                timeout=self.start_gap or POLL_SECONDS,
                return_when=asyncio.FIRST_COMPLETED,
            )
        else:
            await asyncio.sleep(self.start_gap)

    async def stop_running(self) -> None:
        """Leave nothing behind when the loop itself ends early."""
        for item in self.running:
            item.execution.cancel()
        for item in self.running:
            try:
                result = await item.execution
            except asyncio.CancelledError:
                result = interrupted_result(False)
            self.queue.interrupt(item.ident, item.token, result)


async def run_queue(
    root: Path,
    max_running: int = 1,
    *,
    max_stuck: int = 0,
    stop: asyncio.Event | None = None,
    cluster: ClusterSettings | None = None,
    evidence_store: EvidenceStore | None = None,
    prices: Prices | None = None,
) -> list[Message]:
    """Run until the queue is empty, the engine is stopped or too many are stuck."""
    limit = MAX_RUNNING_DOCKER if cluster is None else MAX_RUNNING_CLUSTER
    if type(max_running) is not int or not 1 <= max_running <= limit:
        raise ValueError(f"max_running must be between 1 and {limit}")
    if type(max_stuck) is not int or not 0 <= max_stuck < max_running:
        raise ValueError("max_stuck must be at least 0 and less than max_running")
    root = root.resolve()
    lock = SupervisorLock(root)
    try:
        queue = Queue(root)
        controller = Controller(
            queue,
            max_running,
            max_stuck,
            stop or asyncio.Event(),
            cluster,
            evidence_store,
        )
        reader = None if cluster is None else ClusterReader(cluster)
        async with monitored(root, reader, prices, evidence_store):
            await controller.run()
        return queue.rows()
    finally:
        lock.close()
