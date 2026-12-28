"""Harbor environment for tasks on the XFCE desktop.

One attempt owns one desktop. `chatter` tasks add a Chatter world, which the
desktop's browser reaches through the firewall and nothing else can. The agent
drives the desktop from this host; the desktop itself has no network. solve.sh runs
inside the desktop, with exactly the reach the agent has.
"""

import asyncio
import json
import sys
import uuid
from collections.abc import Coroutine
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from harbor.environments.capabilities import EnvironmentCapabilities
from host_environment import SCRIPT_TIMEOUT, HostEnvironment, InfrastructureError

from chatter_rollout.attempt import run_attempt
from chatter_rollout.options import AttemptOptions
from harness.desktop import DesktopCommandError, command
from harness.desktop_runtime import Desktop
from harness.desktop_session import run_on_desktop
from harness.desktop_tasks import INVOICE, FileTask
from harness.evidence import save

# Longer than any agent's own time limit: that one should always end the attempt.
EXECUTION_TIMEOUT = 1500


@dataclass(frozen=True)
class DesktopTask:
    files: FileTask
    chatter: str | None = None  # the Chatter scenario, for tasks that use it


TASKS = {
    "file-invoice": DesktopTask(INVOICE),
    "invoice-handoff": DesktopTask(INVOICE, chatter="invoice-handoff-v1"),
}


class DesktopEnvironment(HostEnvironment):
    """After start(), `desktop` and `task` are what DesktopAgent drives and grades."""

    def __init__(
        self,
        *args,
        image: str,
        firewall_image: str,
        runtime_root: str,
        postgres_image: str | None = None,
        frontend: str | None = None,
        **kwargs,
    ):
        self.image = image
        self.firewall_image = firewall_image
        self.runtime_root = Path(runtime_root)
        self.postgres_image = postgres_image
        self.frontend = frontend
        self.desktop: Desktop | None = None
        super().__init__(*args, **kwargs)
        if self.environment_name not in TASKS:
            raise ValueError(f"no desktop task {self.environment_name!r}")
        self.task = TASKS[self.environment_name]
        if self.task.chatter and not (postgres_image and frontend):
            raise ValueError("this task needs postgres_image and frontend")

    @staticmethod
    def type() -> str:
        return "xfce-desktop"

    @property
    def capabilities(self) -> EnvironmentCapabilities:
        return EnvironmentCapabilities(disable_internet=True)

    async def start(self, force_build: bool) -> None:
        self.attempt = asyncio.create_task(
            self._chatter_attempt() if self.task.chatter else self._files_attempt()
        )
        if not await self.wait_ready():
            result = await self.attempt
            raise InfrastructureError(f"desktop setup failed: {result['artifacts']}")

    async def _files_attempt(self) -> dict[str, Any]:
        path = self.runtime_root / uuid.uuid4().hex
        await self._run_desktop(None, path / "agent")
        return {"artifacts": str(path)}

    def _chatter_attempt(self) -> Coroutine[Any, Any, dict[str, Any]]:
        assert self.task.chatter and self.postgres_image and self.frontend
        return run_attempt(
            AttemptOptions(
                root=self.runtime_root,
                postgres_image=self.postgres_image,
                frontend=Path(self.frontend),
                mode="desktop",
                scenario=self.task.chatter,
                execution_timeout=EXECUTION_TIMEOUT,
                external_agent=self._run_desktop,
            )
        )

    async def _run_desktop(self, url: str | None, artifacts: Path) -> None:
        artifacts.mkdir(parents=True, exist_ok=True)
        # Harbor deletes a retried trial's directory; this record is kept.
        save(
            artifacts.parent / "trial.json",
            {"trial": self.trial_paths.trial_dir.name, "task": self.environment_name},
        )
        await run_on_desktop(
            artifacts,
            self.image,
            self.firewall_image,
            self.task.files,
            self._offer,
            app_port=urlsplit(url).port if url else None,
        )

    async def _offer(self, desktop: Desktop) -> dict[str, Any]:
        """Hand the verified desktop to Harbor's agent; return what it reported."""
        self.desktop = desktop
        self.ready.set()
        await self.wait_released()
        summary = desktop.path / "summary.json"
        if summary.is_file():
            result: dict[str, Any] = json.loads(summary.read_text())
            return result
        # Harbor's own agents (nop, oracle) leave none.
        return {
            "stop_reason": "done",
            "infrastructure_failure": False,
            "error": None,
            "provider_class": "harbor-stock",
        }

    async def run_solution(self, timeout_sec: int | None) -> int:
        if self.desktop is None:
            raise RuntimeError("environment not ready")
        code, output = 0, b""
        try:
            output = await command(
                *("exec", "-i", self.desktop.name("desktop"), "/bin/sh", "-s"),
                data=self.solution,
                timeout=min(timeout_sec or SCRIPT_TIMEOUT, SCRIPT_TIMEOUT),
            )
        except DesktopCommandError as error:
            code, output = 1, error.stderr
        (self.trial_paths.agent_dir / "oracle.txt").write_bytes(output)
        return code

    def grading_env(self, result: dict[str, Any], reward: Path) -> dict[str, str]:
        assert self.desktop is not None
        return {
            "DESKTOP_PYTHON": sys.executable,
            # The whole attempt when Chatter is graded too, else just its desktop.
            "DESKTOP_ATTEMPT": str(
                Path(result["artifacts"]).resolve()
                if self.task.chatter
                else self.desktop.path.resolve()
            ),
            "DESKTOP_REWARD": str(reward),
        }
