"""Host-side Harbor adapters for trusted, disposable single-origin browser tasks.

Tasks publish /tmp/browser-task.json: {"url": "http://127.0.0.1:PORT/"}.
The URL must reach this trial's UI from the Harbor runner host, not the container.
Harbor owns task lifecycle and verification; generated code stays inside sbx.
"""

import json
import math
import os
import tempfile
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
from harbor.agents.base import BaseAgent
from harbor.environments.base import BaseEnvironment
from harbor.models.agent.context import AgentContext

from harness.browser_protocol import strict_object
from harness.openai import OpenAIProvider
from harness.openrouter import OpenRouterProvider


class BrowserAgent(BaseAgent):
    """Shared configuration and accounting; not a separate interaction mode."""

    mode = ""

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
        **kwargs: Any,
    ) -> None:
        super().__init__(logs_dir=logs_dir, **kwargs)
        if cost_approved is not True and cost_approved != "true":
            raise ValueError("explicit cost_approved=true is required")
        if not self.model_name:
            raise ValueError("model_name is required")
        if provider not in {"openrouter", "openai"}:
            raise ValueError("provider must be openrouter or openai")
        if provider == "openai" and only is not None:
            raise ValueError("only is supported only by OpenRouter")
        self.provider = provider
        self.container_prefix = container_prefix
        self.only = only
        self.image = image
        self.action_limit = int(action_limit)
        if self.action_limit < 1:
            raise ValueError("action_limit must be positive")
        self.timeout = float(timeout)
        self.provider_timeout = float(provider_timeout)
        self.operation_timeout = float(operation_timeout)
        self.execution_timeout = float(execution_timeout)
        if any(
            not math.isfinite(value) or value <= 0
            for value in (
                self.timeout,
                self.provider_timeout,
                self.operation_timeout,
                self.execution_timeout,
            )
        ):
            raise ValueError("timeouts must be finite and positive")
        if self.mode == "browser_code" and not image:
            raise ValueError("browser_code requires an immutable local gateway image")
        self.url: str | None = None

    def version(self) -> str:
        return "0.1.0"

    @property
    def extra_env(self) -> dict[str, str]:
        # Harbor injects these into task exec calls; this agent's settings are host-only.
        return {}

    async def setup(self, environment: BaseEnvironment) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "browser-task.json"
            try:
                await environment.download_file("/tmp/browser-task.json", path)
            except Exception as error:
                raise RuntimeError(
                    "task must publish /tmp/browser-task.json before setup"
                ) from error
            with path.open() as source:
                raw = source.read(4097)
        if len(raw) > 4096:
            raise ValueError("browser task manifest exceeds 4096 characters")
        try:
            manifest = strict_object(raw)
        except (ValueError, TypeError) as error:
            raise ValueError("browser task manifest must be a JSON object") from error
        if set(manifest) != {"url"} or not isinstance(manifest["url"], str):
            raise ValueError("browser task manifest must contain only a URL string")
        url = manifest["url"]
        parsed = urlsplit(url)
        if (
            parsed.scheme != "http"
            or parsed.hostname != "127.0.0.1"
            or parsed.port is None
            or parsed.port == 0
            or parsed.username is not None
            or parsed.password is not None
            or parsed.path not in {"", "/"}
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("task URL must be http://127.0.0.1:PORT/ without secrets")
        self.url = url

    async def run(
        self, instruction: str, environment: BaseEnvironment, context: AgentContext
    ) -> None:
        if self.url is None:
            raise RuntimeError("setup must load the browser task manifest first")
        key_name = (
            "OPENAI_API_KEY" if self.provider == "openai" else "OPENROUTER_API_KEY"
        )
        key = super().extra_env.get(key_name) or os.environ.get(key_name)
        if not key:
            raise ValueError(f"{key_name} is not set")
        artifacts = self.logs_dir / "browser"
        assert self.model_name is not None
        async with httpx.AsyncClient(
            base_url="https://api.openai.com/v1"
            if self.provider == "openai"
            else "https://openrouter.ai/api/v1",
            headers={"Authorization": f"Bearer {key}"},
            timeout=self.provider_timeout,
        ) as http:
            provider = (
                OpenAIProvider if self.provider == "openai" else OpenRouterProvider
            )(
                http,
                self.model_name,
                routing={"only": [self.only], "allow_fallbacks": False}
                if self.only
                else None,
            )
            if self.mode == "visual":
                from harness.visual import run_visual

                summary = await run_visual(
                    provider,
                    instruction,
                    self.url,
                    artifacts,
                    action_limit=self.action_limit,
                    timeout=self.timeout,
                    provider_timeout=self.provider_timeout,
                    operation_timeout=self.operation_timeout,
                )
            else:
                from harness.browser_code import run_browser_code
                from harness.loopback_runtime import LoopbackContainer

                assert self.image is not None
                runtime = LoopbackContainer(
                    self.image,
                    self.url,
                    self.container_prefix
                    if self.container_prefix is not None
                    else f"rollout-{uuid.uuid4().hex}-code",
                    journal=self.logs_dir / "code-resources.json",
                )
                summary = await run_browser_code(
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
        if summary["stop_reason"] not in {"done", "finish", "decision_limit"}:
            raise RuntimeError(
                f"{self.mode} stopped: {summary['stop_reason']}; see browser/summary.json"
            )
        if summary.get("cleanup_errors"):
            raise RuntimeError("browser cleanup failed; see browser/summary.json")

    def populate_context_post_run(self, context: AgentContext) -> None:
        path = self.logs_dir / "browser" / "summary.json"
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
