"""Run many attempts from a trainer's own Python, and return what it can learn from."""

import asyncio
import json
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from harness.token_data import TokenData
from rollout_engine.attempt import AttemptOptions, run_attempt
from rollout_engine.receipt import Message
from rollout_engine.settings import AgentSettings, ClusterSettings
from rollout_engine.task import load_task

COMPLETED = "completed"
LOGS = {
    "tools": "agent/episode.jsonl",
    "visual": "agent/browser/trajectory.jsonl",
    "browser_code": "agent/browser/trajectory.jsonl",
    "desktop": "agent/desktop/trajectory.jsonl",
}


@dataclass(frozen=True, kw_only=True)
class Turn:
    """One reply of the model."""

    reply: Message
    finish_reason: str | None
    tokens: TokenData | None  # only from a model server that was asked for them


@dataclass(frozen=True, kw_only=True)
class Rollout:
    attempt_id: str
    task: str
    # "completed" means that the agent ended by itself and was graded.
    status: str
    # None whenever the agent cannot be blamed or praised for the result. Never read it as 0.
    reward: float | None
    error: str | None
    turns: tuple[Turn, ...]
    folder: Path


async def run_rollouts(
    tasks: Sequence[Path],
    agent: AgentSettings,
    *,
    root: Path,
    repeats: int = 1,
    max_running: int = 1,
    cluster: ClusterSettings | None = None,
) -> list[Rollout]:
    """Run every task `repeats` times, at most `max_running` at once.

    Returns every rollout, also the failed ones, in the order of the tasks. Cancelling
    stops the agents and returns only after every world has been removed.
    """
    if repeats < 1 or max_running < 1:
        raise ValueError("repeats and max_running must be positive")
    for task in tasks:
        load_task(task)  # report a broken task before anything runs
    planned = [
        AttemptOptions(root=root, task=task, agent=agent, cluster=cluster)
        for task in tasks
        for _ in range(repeats)
    ]
    slots = asyncio.Semaphore(max_running)

    async def run_one(options: AttemptOptions) -> Rollout:
        async with slots:
            return read_rollout(await run_attempt(options))

    async with asyncio.TaskGroup() as group:
        running = [group.create_task(run_one(options)) for options in planned]
    return [one.result() for one in running]


def read_rollout(receipt: Message) -> Rollout:
    folder = Path(receipt["artifacts"])
    status = receipt["primary"]["outcome"]
    reward = receipt.get("reward") if status == COMPLETED else None
    if status == COMPLETED and reward is None:
        status = "verification_error"
    return Rollout(
        attempt_id=receipt["attempt_id"],
        task=receipt["task"],
        status=status,
        reward=reward,
        error=read_error(receipt, status),
        turns=tuple(read_turns(folder, receipt["agent"])),
        folder=folder,
    )


def read_error(receipt: Message, status: str) -> str | None:
    """Why there is no reward, or what an attempt with a reward left behind."""
    if status == "verification_error":
        reason = receipt.get("verification", {}).get("reason")
        return reason or "the agent could not be stopped, so nothing was graded"
    if status != COMPLETED:
        primary = receipt["primary"]
        error = primary.get("error") or primary.get("message")
        return str(error or primary.get("stop_reason") or status)
    if receipt["cleanup"]["status"] != "complete":
        return "the world was not fully removed; see attempt.json"
    return None


def read_turns(folder: Path, agent: str) -> Iterator[Turn]:
    log = folder / LOGS.get(agent, "")
    if not log.is_file():
        return
    for row in read_rows(log):
        if "reply" not in row:
            continue  # the screen agents also log what they saw
        call = row.get("provider_call") or {}
        tokens = call.get("tokens")
        yield Turn(
            reply=row["reply"],
            finish_reason=call.get("finish_reason"),
            tokens=TokenData(**tokens) if tokens else None,
        )


def read_rows(log: Path) -> Iterator[dict[str, Any]]:
    """The log's lines, without a last one that a stopped agent left half written."""
    for line in log.read_text(encoding="utf-8").splitlines():
        try:
            yield json.loads(line)
        except ValueError:
            return
