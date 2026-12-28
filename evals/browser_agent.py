"""Host-side Harbor adapters for trusted, disposable single-origin browser tasks.

The task's Compose file has an `app` service that publishes its port 8080 on this
host's 127.0.0.1. The agents open it there; nothing runs in the task's main container.
Harbor owns task lifecycle and verification; generated code stays inside sbx.
provider="scripted" with script=PATH replays a fixed JSON list of turns instead
of calling a model: each item is {"tool": NAME, "arguments": {...}} or
{"content": TEXT}. It makes no paid calls and needs no cost approval.
"""

import hashlib
import json
import os
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from harbor.agents.base import BaseAgent
from harbor.agents.capabilities import AgentCapabilities
from harbor.environments.base import BaseEnvironment
from harbor.environments.docker.docker import DockerEnvironment
from harbor.models.agent.context import AgentContext
from harbor.models.trajectories import Agent
from harbor_trajectory import write_trajectory

from harness.attempt import check_limits
from harness.model_client import SERVICES, open_provider, pinned
from harness.provider import Message, ScriptedProvider, load_script

APP = ("app", "8080")


class BrowserAgent(BaseAgent):
    """Shared configuration and accounting; not a separate interaction mode."""

    # A task may also offer MCP tools, and Harbor refuses agents that do not take them.
    # These agents take them and leave them unused: they act through the screen only.
    capabilities = AgentCapabilities(mcp_servers=True, atif=True)
    mode = ""
    artifacts_name = "browser"

    def __init__(
        self,
        logs_dir: Path,
        cost_approved: bool | str = False,
        only: str | None = None,
        image: str | None = None,
        action_limit: int | str = 30,
        timeout: float | str = 120,
        provider_timeout: float | str = 30,
        operation_timeout: float | str = 5,
        execution_timeout: float | str = 10,
        provider: str = "openrouter",
        container_prefix: str | None = None,
        script: str | dict[str, str] | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(logs_dir=logs_dir, **kwargs)
        self.scripts: dict[str, list[Message]] | None = None
        if provider == "scripted":
            if script is None or only is not None:
                raise ValueError("scripted provider needs script and no host pin")
            if isinstance(script, dict):
                # One script per task directory name, chosen once the trial starts.
                self.scripts = {
                    task: load_script(Path(path)) for task, path in script.items()
                }
            else:
                self.script = load_script(Path(script))
        elif cost_approved is not True and cost_approved != "true":
            raise ValueError("explicit cost_approved=true is required")
        if not self.model_name:
            raise ValueError("model_name is required")
        if provider not in {"openrouter", "openai", "scripted"}:
            raise ValueError("provider must be openrouter, openai or scripted")
        if provider == "openai" and only is not None:
            raise ValueError("only is supported only by OpenRouter")
        self.provider = provider
        self.container_prefix = container_prefix
        self.only = only
        self.image = image
        self.action_limit = int(action_limit)
        self.timeout = float(timeout)
        self.provider_timeout = float(provider_timeout)
        self.operation_timeout = float(operation_timeout)
        self.execution_timeout = float(execution_timeout)
        check_limits(
            self.action_limit,
            self.timeout,
            self.provider_timeout,
            self.operation_timeout,
            self.execution_timeout,
        )
        if self.mode == "browser_code" and not image:
            raise ValueError("browser_code requires an immutable local gateway image")
        self.url: str | None = None
        self.instruction: str | None = None

    def version(self) -> str:
        return "0.1.0"

    @property
    def extra_env(self) -> dict[str, str]:
        # Harbor injects these into task exec calls; this agent's settings are host-only.
        return {}

    def trial_task(self) -> str:
        """This trial's task directory name, from Harbor's trial config.json."""
        config = json.loads((self.logs_dir.parent / "config.json").read_text())
        return Path(config["task"]["path"]).name

    def choose_script(self) -> None:
        """Pick this trial's script when the job gave one per task."""
        if self.scripts is None:
            return
        task = self.trial_task()
        if task not in self.scripts:
            raise ValueError(f"no script for task {task!r}")
        self.script = self.scripts[task]

    async def setup(self, environment: BaseEnvironment) -> None:
        self.choose_script()
        self.url = await published_url(environment)

    @asynccontextmanager
    async def open_provider(self) -> AsyncIterator[Any]:
        """Yield the model provider; host keys never enter the environment."""
        if self.provider == "scripted":
            yield ScriptedProvider(self.script)
            return
        key_name = SERVICES[self.provider].key_name
        key = super().extra_env.get(key_name) or os.environ.get(key_name)
        if not key:
            raise ValueError(f"{key_name} is not set")
        assert self.model_name is not None
        async with open_provider(
            self.model_name,
            key,
            name=self.provider,
            routing=pinned(self.only),
            timeout=self.provider_timeout,
        ) as provider:
            yield provider

    async def run(
        self, instruction: str, environment: BaseEnvironment, context: AgentContext
    ) -> None:
        if self.url is None:
            raise RuntimeError("setup must find the app first")
        self.instruction = instruction
        artifacts = self.logs_dir / self.artifacts_name
        async with self.open_provider() as provider:
            summary = await self.run_mode(provider, instruction, self.url, artifacts)
        if summary["stop_reason"] not in {"done", "finish", "decision_limit"}:
            raise RuntimeError(
                f"{self.mode} stopped: {summary['stop_reason']}; "
                f"see {self.artifacts_name}/summary.json"
            )
        if summary.get("cleanup_errors"):
            raise RuntimeError(
                f"{self.mode} cleanup failed; see {self.artifacts_name}/summary.json"
            )

    async def run_mode(
        self, provider: Any, instruction: str, url: str, artifacts: Path
    ) -> Message:
        if self.mode == "visual":
            from harness.visual import run_visual

            return await run_visual(
                provider,
                instruction,
                url,
                artifacts,
                action_limit=self.action_limit,
                timeout=self.timeout,
                provider_timeout=self.provider_timeout,
                operation_timeout=self.operation_timeout,
            )
        from harness.browser_code import run_browser_code
        from harness.loopback_runtime import LoopbackContainer

        assert self.image is not None
        runtime = LoopbackContainer(
            self.image,
            url,
            self.container_prefix
            if self.container_prefix is not None
            else f"rollout-{trial_attempt_id(self.logs_dir.parent.name)}-code",
            journal=self.logs_dir / "code-resources.json",
        )
        return await run_browser_code(
            provider,
            instruction,
            runtime.target,
            artifacts,
            image=self.image,
            runtime=runtime,
            action_limit=self.action_limit,
            timeout=self.timeout,
            provider_timeout=self.provider_timeout,
            execution_timeout=self.execution_timeout,
            capture_final=False,
        )

    def populate_context_post_run(self, context: AgentContext) -> None:
        artifacts = self.logs_dir / self.artifacts_name
        write_trajectory(
            artifacts / "trajectory.jsonl",
            self.logs_dir,
            agent=Agent(
                name=self.name(), version=self.version(), model_name=self.model_name
            ),
            instruction=self.instruction,
        )
        path = artifacts / "summary.json"
        try:
            summary = json.loads(path.read_text())
        except (FileNotFoundError, json.JSONDecodeError):
            return
        usage = summary.get("usage") or []
        # Missing telemetry remains unknown, not a misleading partial total or zero.
        for attribute, key, nested in (
            ("n_input_tokens", "prompt_tokens", None),
            ("n_output_tokens", "completion_tokens", None),
            ("n_cache_tokens", "cached_tokens", "prompt_tokens_details"),
        ):
            values = []
            for item in usage:
                details = (
                    item.get(nested) if nested and isinstance(item, dict) else item
                )
                values.append(details.get(key) if isinstance(details, dict) else None)
            if (
                values
                and len(values) == len(usage)
                and all(type(value) is int and value >= 0 for value in values)
            ):
                setattr(context, attribute, sum(values))
        context.cost_usd = summary.get("cost_usd")
        context.metadata = {
            **(context.metadata or {}),
            "agent_mode": self.mode,
            "stop_reason": summary["stop_reason"],
            "decisions": summary["decisions"],
        }


async def published_url(environment: BaseEnvironment) -> str:
    """Where this host reaches the trial's app; Docker picked the port."""
    if not isinstance(environment, DockerEnvironment):
        raise TypeError("the screen agents need a task that runs on local Docker")
    # Harbor has no public call for this, and only it knows the trial's Compose project.
    result = await environment._run_docker_compose_command(["port", *APP])
    address = (result.stdout or "").strip()
    if not re.fullmatch(r"127\.0\.0\.1:[1-9]\d*", address):
        raise RuntimeError(f"the app must be published on 127.0.0.1, not {address!r}")
    return f"http://{address}/"


def trial_attempt_id(trial_name: str) -> str:
    """The attempt id a Chatter trial's environment and code sandbox share."""
    return hashlib.sha256(f"chatter-attempt:{trial_name}".encode()).hexdigest()[:32]


class VisualAgent(BrowserAgent):
    mode = "visual"

    @staticmethod
    def name() -> str:
        return "harness-visual"


class BrowserCodeAgent(BrowserAgent):
    mode = "browser_code"

    @staticmethod
    def name() -> str:
        return "harness-browser-code"
