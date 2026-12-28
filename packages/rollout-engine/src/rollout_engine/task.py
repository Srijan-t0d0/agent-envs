"""Read a Harbor task folder: what to start, what to save and how to grade it."""

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

MAIN = "main"


@dataclass(frozen=True)
class Artifact:
    source: str  # an absolute path in the container
    service: str


@dataclass(frozen=True)
class Hook:
    """A command that saves a service's final state once the agent has ended."""

    command: str
    service: str


@dataclass(frozen=True)
class Task:
    path: Path
    instruction: str
    artifacts: tuple[Artifact, ...]
    hooks: tuple[Hook, ...]
    tools_url: str | None
    agent_timeout: float
    verifier_timeout: float

    @property
    def name(self) -> str:
        return self.path.name


def load_task(path: Path) -> Task:
    """Raise if the task needs something this engine does not do."""
    path = path.resolve()
    settings: dict[str, Any] = tomllib.loads((path / "task.toml").read_text())
    verifier = settings.get("verifier", {})
    environment = settings.get("environment", {})
    if "steps" in settings:
        raise ValueError(f"{path.name}: tasks with steps are not supported")
    if verifier.get("environment_mode") != "separate":
        raise ValueError(f"{path.name}: the grader must run in its own container")
    # The Compose file must do the isolating: the engine has no firewall of its own.
    if environment.get("network_mode", "public") != "public":
        raise ValueError(f"{path.name}: only the Compose file may limit the network")
    for needed in ("environment/docker-compose.yaml", "environment/Dockerfile"):
        if not (path / needed).is_file():
            raise ValueError(f"{path.name}: {needed} is missing")
    artifacts = [
        Artifact(item, MAIN)
        if isinstance(item, str)
        else Artifact(item["source"], item.get("service", MAIN))
        for item in settings.get("artifacts", [])
    ]
    if not artifacts:
        raise ValueError(f"{path.name}: nothing is saved for the grader")
    servers = environment.get("mcp_servers", [])
    return Task(
        path=path,
        instruction=(path / "instruction.md").read_text(),
        artifacts=tuple(artifacts),
        hooks=tuple(
            Hook(hook["command"], hook.get("service", MAIN))
            for hook in verifier.get("collect", [])
        ),
        tools_url=servers[0]["url"] if len(servers) == 1 else None,
        agent_timeout=settings.get("agent", {}).get("timeout_sec", 600.0),
        verifier_timeout=verifier.get("timeout_sec", 600.0),
    )
