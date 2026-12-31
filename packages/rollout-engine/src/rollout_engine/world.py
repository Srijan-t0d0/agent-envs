"""One attempt's world: the task's services, wherever they run.

docker_world.py runs them on this machine and kubernetes_world.py in a cluster. The
rest of the engine uses only what is here, so an attempt has the same steps in both.
"""

import json
import re
from abc import ABC, abstractmethod
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from pathlib import Path

from rollout_engine.processes import Processes
from rollout_engine.task import MAIN, Artifact, Task

BUILD_SECONDS = 600
START_SECONDS = 240
HOOK_SECONDS = 90


def project_name(ident: str) -> str:
    """Everything an attempt creates carries this name, so it can be found later."""
    return f"rollout-{ident}"


def read_attempt_id(project: str) -> str | None:
    """The attempt that the name belongs to, or None if it is not one of ours."""
    found = re.fullmatch(r"rollout-([0-9a-f]{32})", project)
    return found and found[1]


class AgentContainerLost(Exception):
    """The agent's container ended by itself, so the agent was cut short."""


class TaskWorld(ABC):
    def __init__(self, ident: str, task: Task, folder: Path) -> None:
        self.ident = ident
        self.project = project_name(ident)
        self.task = task
        self.folder = folder

    @abstractmethod
    async def start(self, processes: Processes) -> None:
        """Start every service and wait until all are healthy."""

    @abstractmethod
    async def list_services(self) -> list[str]:
        """The task's running services. The grader is not one of them."""

    @abstractmethod
    async def run_inside(
        self, service: str, *command: str, output: Path, env: dict[str, str]
    ) -> int:
        """Run a program in a service's container and return its exit status."""

    @abstractmethod
    async def stream_inside(
        self, service: str, *command: str, write: Callable[[bytes], object]
    ) -> int:
        """Run a program in a service's container, passing on its output as it comes.

        Cancelling stops the passing on, not always the program.
        """

    @abstractmethod
    async def copy_in(self, service: str, source: Path, target: str) -> None: ...

    @abstractmethod
    async def copy_out(self, service: str, source: str, target: Path) -> None: ...

    @abstractmethod
    async def is_agent_container_running(self) -> bool: ...

    @abstractmethod
    async def stop_agent_container(self) -> None:
        """Return only once nothing in it can still run."""

    @abstractmethod
    async def grade(self, processes: Processes) -> tuple[float | None, str]:
        """Run the task's tests in a fresh container with no network.

        Returns the reward, or None when the tests could not decide.
        """

    @abstractmethod
    async def save_logs(self) -> None:
        """Save what the services printed, to help find out what went wrong."""

    @abstractmethod
    def service_opened(
        self, service: str, port: int
    ) -> AbstractAsyncContextManager[str]:
        """Give a URL on 127.0.0.1 where this machine reaches a service."""

    async def save_final_state(self) -> list[str]:
        """Run the task's hooks and copy its artifacts; return what went wrong.

        As in Harbor, the agent's container is saved and stopped before any other
        service is asked for its state, so nothing can still act for the agent.

        Raise AgentContainerLost if it had ended before that. The agent was cut short, so
        what it left behind says nothing about what it can do. It is saved all the same.
        """
        was_running = await self.is_agent_container_running()
        problems: list[str] = []
        services = {hook.service for hook in self.task.hooks} | {
            artifact.service for artifact in self.task.artifacts
        }
        await self._save_service(MAIN, problems)
        await self.stop_agent_container()
        for service in sorted(services - {MAIN}):
            await self._save_service(service, problems)
        if not was_running:
            raise AgentContainerLost(
                "the agent's container ended before the engine stopped it"
            )
        return problems

    async def _save_service(self, service: str, problems: list[str]) -> None:
        for hook in self.task.hooks:
            if hook.service == service:
                try:
                    await self._run_hook(service, hook.command)
                except Exception as error:  # noqa: BLE001 - the grader decides what this means
                    problems.append(f"hook in {service}: {type(error).__name__}")
        for artifact in self.task.artifacts:
            if artifact.service == service:
                try:
                    target = self.saved(artifact)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    await self.copy_out(service, artifact.source, target)
                except Exception as error:  # noqa: BLE001
                    problems.append(f"{artifact.source}: {type(error).__name__}")

    @abstractmethod
    async def _run_hook(self, service: str, command: str) -> None: ...

    def saved(self, artifact: Artifact) -> Path:
        return self.folder / "artifacts" / artifact.service / artifact.source.strip("/")


def read_reward(folder: Path) -> tuple[float | None, str]:
    """Read reward.txt or reward.json, whichever the task's tests wrote."""
    try:
        if (folder / "reward.txt").is_file():
            return float((folder / "reward.txt").read_text()), "graded"
        reward = json.loads((folder / "reward.json").read_text())["reward"]
        return float(reward), "graded"
    except (OSError, ValueError, KeyError, TypeError) as error:
        return None, f"the tests left no reward: {type(error).__name__}"
