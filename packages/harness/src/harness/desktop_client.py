"""A task's desktop as the agent loop sees it, when somebody else owns the container.

The runner (Harbor or the rollout engine) starts the desktop, saves its files, grades
them and removes it. run_desktop_agent only gets the screen, mouse and keyboard.
"""

import json
from pathlib import Path
from typing import Any

from harness.desktop import Executor
from harness.desktop_files import Tree
from harness.desktop_profiles import XFCE


class TaskDesktop:
    def __init__(self, executor: Executor, path: Path) -> None:
        self.executor = executor
        self.path = path
        self.receipt: dict[str, Any] = {"attempt_id": executor.attempt_id}

    async def check(self) -> None:
        """The screen must be as the scripts and the prompt describe it."""
        ready = await self.executor.guest(
            "/usr/bin/python3", "/opt/desktop/guest.py", "readiness"
        )
        XFCE.check(json.loads(ready))

    def verified_executor(self) -> Executor:
        return self.executor

    async def freeze_and_grade(self, expected: bytes | Tree) -> None:
        self.executor.stopped = True

    async def close(self) -> None:
        pass
