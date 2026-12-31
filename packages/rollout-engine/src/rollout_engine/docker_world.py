"""A world on this machine: the task's Compose project and its grader.

Everything is named after the attempt, so it can be found and removed later without
knowing how far the attempt got.
"""

import asyncio
import io
import os
import re
import tarfile
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from pathlib import Path

from harness.desktop import command as docker
from rollout_engine.compose import compose_arguments, save_base
from rollout_engine.evidence.steps import Step, step_timed
from rollout_engine.processes import Processes
from rollout_engine.task import MAIN, Task
from rollout_engine.world import (
    BUILD_SECONDS,
    HOOK_SECONDS,
    START_SECONDS,
    TaskWorld,
    project_name,
    read_reward,
)

PROJECT_LABEL = "com.docker.compose.project"


class DockerWorld(TaskWorld):
    def __init__(self, ident: str, task: Task, folder: Path) -> None:
        super().__init__(ident, task, folder)
        self.compose = compose_arguments(self.project, task.path, folder)

    async def start(self, processes: Processes) -> None:
        """Build the agent's image, start every service and wait until all are healthy."""
        save_base(self.task, self.folder)
        # These outlive a killed supervisor, so they are recorded like the agent is.
        with step_timed(self.folder, Step.BUILD_IMAGES):
            await processes.run(
                "build", "docker", *self.compose, "build", timeout=BUILD_SECONDS
            )
        # Compose starts them and waits in one command, so it is one step here.
        with step_timed(self.folder, Step.START_CONTAINERS):
            await processes.run(
                *("start", "docker", *self.compose, "up", "--detach", "--wait"),
                timeout=START_SECONDS,
            )

    async def container(self, service: str) -> str:
        ident = await docker(*self.compose, "ps", "-a", "-q", service)
        return ident.decode().strip()

    async def list_services(self) -> list[str]:
        output = await docker(
            *self.compose, "ps", "--services", "--status", "running", timeout=30
        )
        return output.decode().split()

    @asynccontextmanager
    async def service_opened(self, service: str, port: int) -> AsyncGenerator[str]:
        """The task publishes the service itself; Docker picked the port."""
        output = await docker(*self.compose, "port", service, str(port))
        address = output.decode().strip()
        if not re.fullmatch(r"127\.0\.0\.1:[1-9]\d*", address):
            raise RuntimeError(f"{service} must be published on 127.0.0.1")
        yield f"http://{address}/"

    async def run_inside(
        self, service: str, *command: str, output: Path, env: dict[str, str]
    ) -> int:
        container = await self.container(service)
        names = [item for name in env for item in ("--env", name)]
        with output.open("wb") as stream:
            process = await asyncio.create_subprocess_exec(
                *("docker", "exec", *names, container, *command),
                env={**os.environ, **env},  # values stay out of the process list
                stdout=stream,
                stderr=asyncio.subprocess.STDOUT,
            )
            return await process.wait()

    async def stream_inside(
        self, service: str, *command: str, write: Callable[[bytes], object]
    ) -> int:
        process = await asyncio.create_subprocess_exec(
            *("docker", "exec", await self.container(service), *command),
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        assert process.stdout is not None
        try:
            while data := await process.stdout.read(65536):
                write(data)
            return await process.wait()
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()

    async def copy_in(self, service: str, source: Path, target: str) -> None:
        container = await self.container(service)
        await docker("cp", str(source), f"{container}:{target}", timeout=60)

    async def copy_out(self, service: str, source: str, target: Path) -> None:
        container = await self.container(service)
        await docker("cp", f"{container}:{source}", str(target), timeout=60)

    async def is_agent_container_running(self) -> bool:
        return MAIN in await self.list_services()

    async def stop_agent_container(self) -> None:
        await docker(*self.compose, "stop", MAIN, timeout=60)

    async def _run_hook(self, service: str, command: str) -> None:
        await docker(
            *(*self.compose, "exec", "-T", service, "sh", "-c", command),
            timeout=HOOK_SECONDS,
        )

    async def grade(self, processes: Processes) -> tuple[float | None, str]:
        name = f"{self.project}-grader"
        await processes.run(
            *("grader-build", "docker", "build", "--quiet", "--tag", name),
            str(self.task.path / "tests"),
            timeout=BUILD_SECONDS,
        )
        await docker(
            *("create", "--name", name, "--network", "none"),
            *("--label", f"{PROJECT_LABEL}={self.project}"),
            *("--entrypoint", "bash", name, "/tests/test.sh"),
        )
        await docker("cp", "-", f"{name}:/", data=self._artifact_archive())
        await processes.run(
            *("grader", "docker", "start", "--attach", name),
            timeout=self.task.verifier_timeout,
            check=False,  # its status is read below
        )
        code = int(await docker("wait", name, timeout=10))
        folder = self.folder / "verifier"
        folder.mkdir(exist_ok=True)
        if code != 0:
            return None, f"the tests exited with status {code}"
        await docker("cp", f"{name}:/logs/verifier/.", str(folder))
        return read_reward(folder)

    def _artifact_archive(self) -> bytes:
        """The saved files as a tar, at the paths they had in the task's containers."""
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w") as archive:
            for artifact in self.task.artifacts:
                if self.saved(artifact).exists():
                    archive.add(self.saved(artifact), artifact.source.strip("/"))
        return buffer.getvalue()

    async def save_logs(self) -> None:
        output = await docker(
            *self.compose, "logs", "--no-color", "--tail", "2000", timeout=30
        )
        (self.folder / "containers.log").write_bytes(output)


async def _labelled(kind: str, project: str) -> list[str]:
    everything = ["-a"] if kind == "container" else []
    label = f"label={PROJECT_LABEL}={project}"
    output = await docker(kind, "ls", "-q", *everything, "--filter", label)
    return output.decode().split()


async def _images(project: str) -> list[str]:
    names = await docker(
        "image",
        "ls",
        "--format",
        "{{.Repository}}",
        "--filter",
        f"reference={project}*",
    )
    return names.decode().split()


async def remove_everything(ident: str) -> list[str]:
    """Remove all that carries this attempt's name; return what is still there.

    This needs no Compose file, so it also works for an attempt whose folder is damaged.
    """
    project = project_name(ident)
    if containers := await _labelled("container", project):
        await docker("rm", "--force", "--volumes", *containers, timeout=60)
    for kind in ("network", "volume"):
        if found := await _labelled(kind, project):
            await docker(kind, "rm", *found, timeout=30)
    if images := await _images(project):
        await docker("image", "rm", *images, timeout=30)
    return [
        f"{kind} {found}"
        for kind in ("container", "network", "volume")
        for found in await _labelled(kind, project)
    ] + [f"image {name}" for name in await _images(project)]
