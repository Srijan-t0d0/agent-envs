"""Harbor environment test double for agent adapter tests."""

from contextvars import ContextVar
from unittest.mock import AsyncMock

from harbor.environments.base import ExecResult
from harbor.environments.docker.docker import DockerEnvironment


class MockEnvironment(DockerEnvironment):
    def __init__(self) -> None:
        self.download_mock = AsyncMock()
        self.upload_mock = AsyncMock()
        self.exec_mock = AsyncMock()
        self.compose_mock = AsyncMock()
        self._exec_env_overlays = ContextVar("test-overlays", default=())
        self._persistent_env = {}

    async def download_file(self, source_path, target_path):
        await self.download_mock(source_path, target_path)

    async def upload_file(self, source_path, target_path):
        await self.upload_mock(source_path, target_path)

    async def exec(self, command: str, *args, **kwargs) -> ExecResult:
        return await self.exec_mock(command, *args, **kwargs)

    async def _run_docker_compose_command(self, command, **kwargs) -> ExecResult:
        return await self.compose_mock(command, **kwargs)
