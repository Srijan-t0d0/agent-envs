"""Harbor agent: a model drives the XFCE desktop from screenshots.

It takes the live desktop from DesktopEnvironment in this process, so it works only
with that environment. Providers, scripts and accounting come from BrowserAgent; the
loop is harness.desktop_agent. An attempt that says nothing about the model raises
InfrastructureError, which skips grading and lets the job retry it.
"""

import shutil
from pathlib import Path
from typing import Any

from browser_agent import BrowserAgent
from desktop_environment import DesktopEnvironment
from harbor.environments.base import BaseEnvironment
from harbor.models.agent.context import AgentContext
from host_environment import InfrastructureError

from harness.desktop_agent import FRAMES, FULL, Frame, run_desktop_agent


class DesktopAgent(BrowserAgent):
    mode = "desktop"
    artifacts_name = "desktop"

    def __init__(
        self,
        logs_dir: Path,
        frame: Frame = "pixels",
        action_limit: int | str = 50,
        timeout: float | str = 900,
        provider_timeout: float | str = 60,
        **kwargs: Any,
    ) -> None:
        if frame not in FRAMES:
            raise ValueError(f"frame must be one of {FRAMES}")
        self.frame = frame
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
        if not isinstance(environment, DesktopEnvironment):
            raise TypeError("DesktopAgent needs DesktopEnvironment")
        self.choose_script()

    async def run(
        self, instruction: str, environment: BaseEnvironment, context: AgentContext
    ) -> None:
        assert isinstance(environment, DesktopEnvironment)
        desktop = environment.desktop
        assert desktop is not None
        try:
            async with self.open_provider() as provider:
                summary = await run_desktop_agent(
                    provider,
                    instruction,
                    desktop,
                    environment.task.files.expected,
                    frame=self.frame,
                    surface=FULL,
                    action_limit=self.action_limit,
                    timeout=self.timeout,
                    provider_timeout=self.provider_timeout,
                )
        finally:
            self._copy_logs(desktop.path)
        if summary["infrastructure_failure"]:
            raise InfrastructureError(f"{summary['stop_reason']}: see {desktop.path}")

    def _copy_logs(self, attempt: Path) -> None:
        """Screenshots stay with the attempt; Harbor gets the text."""
        logs = self.logs_dir / self.artifacts_name
        logs.mkdir(parents=True, exist_ok=True)
        for name in ("summary.json", "trajectory.jsonl"):
            if (attempt / name).is_file():
                shutil.copyfile(attempt / name, logs / name)
