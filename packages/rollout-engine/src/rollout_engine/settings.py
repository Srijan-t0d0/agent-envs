"""What to run: which agent, and the jobs that combine agents with tasks."""

import ipaddress
import math
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Any

from harness.docker_cli import image_id
from harness.model_server import ModelServer
from rollout_engine.task import load_task

SCRIPTED = {"python"}
UNSCRIPTED = {"solution", "nothing"}
# These need a model, or a script of fixed replies that stands in for one.
MODELS = {"tools", "visual", "browser_code", "desktop"}
KINDS = SCRIPTED | UNSCRIPTED | MODELS


@dataclass(frozen=True, kw_only=True)
class AgentSettings:
    kind: str
    # One file, or one per task name. Paths are relative to where the job is submitted.
    script: str | dict[str, str] | None = None
    model: str | None = None
    # A model on a server of your own, which costs nothing per call.
    model_server: ModelServer | None = None
    provider: str = "openrouter"
    only: str | None = None
    # A paid model runs only when the job says so.
    cost_approved: bool = False
    image: str | None = None
    action_limit: int = 30
    # Whether one reply of the desktop agent may hold several actions.
    batch_actions: bool = True
    timeout: float = 300
    provider_timeout: float = 60

    def __post_init__(self) -> None:
        if self.kind not in KINDS:
            raise ValueError(f"agent kind must be one of {sorted(KINDS)}")
        if self.kind in SCRIPTED and self.script is None:
            raise ValueError(f"{self.kind} needs a script")
        if self.kind in UNSCRIPTED and (self.script or self.model or self.model_server):
            raise ValueError(f"{self.kind} takes no script or model")
        if self.kind in MODELS:
            choices = (self.script, self.model, self.model_server)
            if sum(choice is not None for choice in choices) != 1:
                raise ValueError(
                    f"{self.kind} needs one of: a script, a model, a model server"
                )
            if self.model is not None and self.cost_approved is not True:
                raise ValueError("a model costs money: set cost_approved to true")
        if self.kind == "browser_code":
            if self.image is None:
                raise ValueError("browser_code needs the gateway image's ID")
            image_id(self.image)
        if self.provider not in {"openrouter", "openai"}:
            raise ValueError("provider must be openrouter or openai")
        if self.kind == "tools" and self.provider != "openrouter":
            raise ValueError("the tools agent calls OpenRouter or a model server only")
        if self.model_server is not None and self.only is not None:
            raise ValueError("only picks a host of OpenRouter, not of a model server")
        if type(self.batch_actions) is not bool:
            raise ValueError("batch_actions must be true or false")
        if self.action_limit < 1 or self.timeout <= 0 or self.provider_timeout <= 0:
            raise ValueError("limits must be positive")

    @classmethod
    def read(cls, value: Any) -> "AgentSettings":
        """Unknown keys are refused, so a key or password cannot end up in the queue."""
        if not isinstance(value, dict) or set(value) - {f.name for f in fields(cls)}:
            raise ValueError("unknown agent settings")
        server = ModelServer.read(value.get("model_server"))
        return cls(**{**value, "model_server": server})

    def script_for(self, task: str) -> Path | None:
        script = self.script.get(task) if isinstance(self.script, dict) else self.script
        return Path(script) if script is not None else None


@dataclass(frozen=True, kw_only=True)
class ClusterSettings:
    """Which Kubernetes cluster runs the worlds. It is always named, never guessed:
    the current context of kubectl may be somebody's production cluster."""

    context: str
    registry: str  # where the cluster gets its images, such as localhost:5001
    kubeconfig: str | None = None  # without one, kubectl's own file
    # How an agent reaches a desktop: "exec" and "forward" go through the cluster's API,
    # with a new connection for each program or one for the whole attempt. An address
    # range, such as 10.0.1.5/32, is where the engine runs and may connect directly.
    desktop_access: str = "exec"

    def __post_init__(self) -> None:
        if self.desktop_access not in {"exec", "forward"}:
            ipaddress.ip_network(self.desktop_access)

    @classmethod
    def read(cls, value: Any) -> "ClusterSettings | None":
        return None if value is None else cls(**value)

    def check_agent(self, agent: AgentSettings) -> None:
        if agent.kind not in {"solution", "nothing", "python", "tools", "desktop"}:
            raise ValueError(f"{agent.kind} runs only with Docker, not in a cluster")


@dataclass(frozen=True, kw_only=True)
class Prices:
    """What a cluster costs while it exists, whether or not attempts run."""

    machine_usd_per_hour: float  # for each machine
    cluster_usd_per_hour: float  # for the cluster itself, without its machines

    def __post_init__(self) -> None:
        for price in (self.machine_usd_per_hour, self.cluster_usd_per_hour):
            if not 0 <= price < math.inf:
                raise ValueError("a price must be a number of dollars, 0 or more")


def plan_job(config: Any, folder: Path) -> list[tuple[str, dict[str, Any], int]]:
    """Check a job and list its attempts: (task path, agent settings, repeat).

    Everything is checked here, so that a mistake is reported before anything runs.
    """
    known = {"tasks", "agents", "repeats", "retries"}
    if not isinstance(config, dict) or set(config) - known:
        raise ValueError("a job has tasks, agents, repeats and retries")
    repeats = config.get("repeats", 1)
    if type(repeats) is not int or not 1 <= repeats <= 100:
        raise ValueError("repeats must be from 1 to 100")
    retries = config.get("retries", 0)
    if type(retries) is not int or not 0 <= retries <= 10:
        raise ValueError("retries must be from 0 to 10")
    if not config.get("tasks") or not config.get("agents"):
        raise ValueError("a job needs at least one task and one agent")
    tasks = [load_task(folder / path) for path in config["tasks"]]
    planned = []
    for value in config["agents"]:
        agent = AgentSettings.read(value)
        for task in tasks:
            settings = asdict(agent)
            if agent.script is not None:
                script = agent.script_for(task.name)
                if script is None or not (folder / script).is_file():
                    raise ValueError(f"no script for {task.name}")
                settings["script"] = str((folder / script).resolve())
            planned += [(str(task.path), settings, index) for index in range(repeats)]
    return planned
