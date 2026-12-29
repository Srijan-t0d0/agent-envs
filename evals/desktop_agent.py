"""Harbor agent: a model drives the XFCE desktop from screenshots.

The desktop is the task's main container. Each click, key and screenshot is one Harbor
exec there, so the agent works with any Harbor environment that can run the task.
Providers, scripts and accounting come from BrowserAgent; the loop is
harness.desktop_agent. The task, not this agent, saves and grades the files. An attempt
that says nothing about the model raises InfrastructureError, which lets the job retry.
"""

import base64
import shlex
from pathlib import Path
from typing import Any

from browser_agent import BrowserAgent
from harbor.environments.base import BaseEnvironment
from harbor.models.agent.context import AgentContext

from harness.desktop import Executor
from harness.desktop_agent import (
    FRAMES,
    FULL,
    FULL_ONE_ACTION,
    Frame,
    run_desktop_agent,
)
from harness.desktop_client import TaskDesktop

# Harbor's exec starts Docker Compose each time, which is slower than docker exec.
EXEC_SECONDS = 20


class InfrastructureError(Exception):
    """The attempt says nothing about the model; jobs retry it by this type name."""


class HarborExecutor(Executor):
    """The same mouse, keyboard and screenshots, sent through Harbor."""

    def __init__(self, environment: BaseEnvironment, ident: str, path: Path) -> None:
        super().__init__("main", ident, path, operation_timeout=EXEC_SECONDS)
        self.environment = environment

    async def guest(self, *args: str, data: bytes | None = None) -> bytes:
        # Harbor passes text only, so bytes travel as base64 in both directions.
        command = shlex.join(args)
        if data is not None:
            command = f"echo {base64.b64encode(data).decode()} | base64 -d | {command}"
        result = await self.environment.exec(
            f"set -o pipefail; {command} | base64 -w 0", timeout_sec=EXEC_SECONDS
        )
        if result.return_code != 0:
            raise RuntimeError(f"desktop command failed: {args[0]}")
        return base64.b64decode(result.stdout or "")


class DesktopAgent(BrowserAgent):
    mode = "desktop"
    artifacts_name = "desktop"
    desktop: TaskDesktop | None = None

    def __init__(
        self,
        logs_dir: Path,
        frame: Frame = "pixels",
        action_limit: int | str = 50,
        timeout: float | str = 900,
        provider_timeout: float | str = 60,
        batch_actions: bool | str = True,
        **kwargs: Any,
    ) -> None:
        if frame not in FRAMES:
            raise ValueError(f"frame must be one of {FRAMES}")
        self.frame = frame
        # Harbor's command line passes text.
        batch = {"true": True, "false": False}[str(batch_actions).lower()]
        self.surface = FULL if batch else FULL_ONE_ACTION
        super().__init__(
            logs_dir=logs_dir,
            action_limit=action_limit,
            timeout=timeout,
            provider_timeout=provider_timeout,
            **kwargs,
        )

    @staticmethod
    def name() -> str:
        return "harness-desktop"

    async def setup(self, environment: BaseEnvironment) -> None:
        self.choose_script()
        path = self.logs_dir / self.artifacts_name
        path.mkdir(parents=True, exist_ok=True)
        executor = HarborExecutor(environment, self.logs_dir.parent.name, path)
        self.desktop = TaskDesktop(executor, path)
        await self.desktop.check()

    async def run(
        self, instruction: str, environment: BaseEnvironment, context: AgentContext
    ) -> None:
        if self.desktop is None:
            raise RuntimeError("setup must find the desktop first")
        self.instruction = instruction
        async with self.open_provider() as provider:
            summary = await run_desktop_agent(
                provider,
                instruction,
                self.desktop,
                b"",
                frame=self.frame,
                surface=self.surface,
                action_limit=self.action_limit,
                timeout=self.timeout,
                provider_timeout=self.provider_timeout,
            )
        if summary["infrastructure_failure"]:
            raise InfrastructureError(f"{summary['stop_reason']}: {summary['error']}")
