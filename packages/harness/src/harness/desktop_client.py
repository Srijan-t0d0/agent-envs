"""A task's desktop as the agent loop sees it, when somebody else owns the container.

The runner (Harbor or the rollout engine) starts the desktop, saves its files, grades
them and removes it. run_desktop_agent only gets the screen, mouse and keyboard.
"""

import asyncio
import base64
import json
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx

from harness.desktop import Executor, RunInside
from harness.desktop_files import Tree
from harness.desktop_profiles import XFCE


@asynccontextmanager
async def desktop_server_opened(url: str, password: str) -> AsyncGenerator[RunInside]:
    """Reach the desktop through its desktop_server.py.

    Only connecting is tried again. A request that was sent may have been carried out,
    so it is never repeated.
    """
    async with httpx.AsyncClient(
        base_url=url,
        headers={"Authorization": f"Bearer {password}"},
        timeout=None,  # each request brings its own
        transport=httpx.AsyncHTTPTransport(retries=3),
    ) as client:

        async def run_inside(
            container: str, /, *args: str, data: bytes = b"", timeout: float
        ) -> bytes:
            request = {"args": args, "data": base64.b64encode(data).decode()}
            async with asyncio.timeout(timeout):
                response = await client.post("/", json=request)
            if response.status_code != 200:
                raise RuntimeError(f"{args[0]} failed on the desktop: {response.text}")
            return response.content

        yield run_inside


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
