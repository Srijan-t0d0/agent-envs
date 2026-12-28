"""The containers of one attempt: the task's Compose project and its grader.

Everything is named after the attempt, so it can be found and removed later without
knowing how far the attempt got.
"""

import io
import json
import re
import tarfile
from pathlib import Path

from harness.desktop import command as docker
from rollout_engine.processes import Processes
from rollout_engine.task import MAIN, Artifact, Task

PROJECT_LABEL = "com.docker.compose.project"
BUILD_SECONDS = 600
START_SECONDS = 240
# Harbor's base Compose file, which the task's own file is written to extend.
BASE = {
    "services": {
        MAIN: {
            "build": {"context": ""},
            "pull_policy": "build",
            "command": ["sh", "-c", "sleep infinity"],
        }
    }
}


def project_name(ident: str) -> str:
    return f"rollout-{ident}"


def compose_arguments(ident: str, task: Path, folder: Path) -> list[str]:
    environment = task / "environment"
    return [
        *("compose", "--project-name", project_name(ident)),
        *("--project-directory", str(environment)),
        *("-f", str(folder / "compose.json")),
        *("-f", str(environment / "docker-compose.yaml")),
    ]


class Containers:
    def __init__(self, ident: str, task: Task, folder: Path) -> None:
        self.project = project_name(ident)
        self.task = task
        self.folder = folder
        self.compose = compose_arguments(ident, task.path, folder)

    # The world

    async def start(self, processes: Processes) -> None:
        """Build the agent's image, start every service and wait until all are healthy."""
        base = json.loads(json.dumps(BASE))
        base["services"][MAIN]["build"]["context"] = str(self.task.path / "environment")
        (self.folder / "compose.json").write_text(json.dumps(base))
        # These outlive a killed supervisor, so they are recorded like the agent is.
        await processes.run(
            "build", "docker", *self.compose, "build", timeout=BUILD_SECONDS
        )
        await processes.run(
            *("start", "docker", *self.compose, "up", "--detach", "--wait"),
            timeout=START_SECONDS,
        )

    async def container(self, service: str) -> str:
        ident = await docker(*self.compose, "ps", "-a", "-q", service)
        return ident.decode().strip()

    async def published_url(self, service: str, port: int) -> str:
        """Where this machine reaches a service; Docker picked the port."""
        output = await docker(*self.compose, "port", service, str(port))
        address = output.decode().strip()
        if not re.fullmatch(r"127\.0\.0\.1:[1-9]\d*", address):
            raise RuntimeError(f"{service} must be published on 127.0.0.1")
        return f"http://{address}/"

    # The final state

    async def save_final_state(self) -> list[str]:
        """Run the task's hooks and copy its artifacts; return what went wrong.

        As in Harbor, the agent's container is saved and stopped before any other
        service is asked for its state, so nothing can still act for the agent.
        """
        problems: list[str] = []
        services = {hook.service for hook in self.task.hooks} | {
            artifact.service for artifact in self.task.artifacts
        }
        await self._save_service(MAIN, problems)
        await docker(*self.compose, "stop", MAIN, timeout=60)
        for service in sorted(services - {MAIN}):
            await self._save_service(service, problems)
        return problems

    async def _save_service(self, service: str, problems: list[str]) -> None:
        for hook in self.task.hooks:
            if hook.service == service:
                try:
                    await docker(
                        *(*self.compose, "exec", "-T", service),
                        *("sh", "-c", hook.command),
                        timeout=90,
                    )
                except Exception as error:  # noqa: BLE001 - the grader decides what this means
                    problems.append(f"hook in {service}: {type(error).__name__}")
        for artifact in self.task.artifacts:
            if artifact.service == service:
                try:
                    await self._copy_out(artifact)
                except Exception as error:  # noqa: BLE001
                    problems.append(f"{artifact.source}: {type(error).__name__}")

    def saved(self, artifact: Artifact) -> Path:
        return self.folder / "artifacts" / artifact.service / artifact.source.strip("/")

    async def _copy_out(self, artifact: Artifact) -> None:
        target = self.saved(artifact)
        target.parent.mkdir(parents=True, exist_ok=True)
        container = await self.container(artifact.service)
        await docker("cp", f"{container}:{artifact.source}", str(target), timeout=60)

    # The grader

    async def grade(self, processes: Processes) -> tuple[float | None, str]:
        """Run the task's tests in a fresh container with no network.

        Returns the reward, or None when the tests could not decide.
        """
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

    # The end

    async def save_logs(self) -> None:
        output = await docker(
            *self.compose, "logs", "--no-color", "--tail", "2000", timeout=30
        )
        (self.folder / "containers.log").write_bytes(output)


def read_reward(folder: Path) -> tuple[float | None, str]:
    """Read reward.txt or reward.json, whichever the task's tests wrote."""
    try:
        if (folder / "reward.txt").is_file():
            return float((folder / "reward.txt").read_text()), "graded"
        reward = json.loads((folder / "reward.json").read_text())["reward"]
        return float(reward), "graded"
    except (OSError, ValueError, KeyError, TypeError) as error:
        return None, f"the tests left no reward: {type(error).__name__}"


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
