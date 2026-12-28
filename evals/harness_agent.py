"""Run the local harness wheel inside a Harbor agent container."""

import asyncio
import json
import os
import shlex
import subprocess
import tempfile
from contextlib import suppress
from pathlib import Path
from typing import Any

from harbor.agents.base import BaseAgent
from harbor.agents.capabilities import AgentCapabilities
from harbor.environments.base import BaseEnvironment
from harbor.models.agent.context import AgentContext
from harbor.models.trajectories import Agent
from harbor_trajectory import write_trajectory

SECONDS_BETWEEN_COPIES = 2.0


class HarnessAgent(BaseAgent):
    capabilities = AgentCapabilities(mcp_servers=True, atif=True)

    def __init__(
        self,
        logs_dir: Path,
        only: str | None = None,
        max_turns: int | str = 20,
        script: str | dict[str, str] | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(logs_dir=logs_dir, **kwargs)
        self.only = only
        self.max_turns = int(max_turns)
        # Fixed turns instead of a model: one file, or one per task directory.
        self.script = script
        if self.max_turns < 1:
            raise ValueError("max_turns must be at least 1")
        self.instruction: str | None = None

    @staticmethod
    def name() -> str:
        return "harness"

    def version(self) -> str:
        return "0.1.0"

    async def setup(self, environment: BaseEnvironment) -> None:
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            build = await asyncio.to_thread(
                subprocess.run,
                [
                    "uv",
                    "build",
                    "--package",
                    "harness",
                    "--wheel",
                    "--out-dir",
                    str(folder),
                ],
                cwd=Path(__file__).resolve().parents[1],
                capture_output=True,
                text=True,
            )
            if build.returncode != 0:
                raise RuntimeError(
                    f"harness build failed (exit {build.returncode}): "
                    f"{build.stdout or ''}{build.stderr or ''}"
                )
            wheel = next(folder.glob("harness-*.whl"))
            destination = f"/tmp/{wheel.name}"
            await environment.upload_file(wheel, destination)
            result = await environment.exec(
                shlex.join(["python", "-m", "pip", "install", destination])
            )
            if result.return_code != 0:
                raise RuntimeError(
                    f"harness install failed (exit {result.return_code}): "
                    f"{result.stdout or ''}{result.stderr or ''}"
                )

    async def run(
        self, instruction: str, environment: BaseEnvironment, context: AgentContext
    ) -> None:
        if not self.model_name:
            raise ValueError("model_name is required")
        self.instruction = instruction
        urls = [server.url for server in self.mcp_servers if server.url]
        if len(urls) != 1:
            raise ValueError("task must declare exactly one MCP server with a URL")
        env = {}
        if self.script is None:
            env["OPENROUTER_API_KEY"] = (
                self.extra_env.get("OPENROUTER_API_KEY")
                or os.environ["OPENROUTER_API_KEY"]
            )
        with tempfile.TemporaryDirectory() as directory:
            task = Path(directory) / "instruction.md"
            task.write_text(instruction)
            await environment.upload_file(task, "/tmp/instruction.md")
        command = [
            "python",
            "-m",
            "harness",
            "/tmp/instruction.md",
            "--mcp-url",
            urls[0],
            "--model",
            self.model_name,
            "--max-turns",
            str(self.max_turns),
            "--log",
            "/logs/agent/episode.jsonl",
            "--summary",
            "/logs/agent/summary.json",
        ]
        if self.only:
            command.extend(["--only", self.only])
        if self.script is not None:
            await environment.upload_file(self._script_path(), "/tmp/script.json")
            command.extend(["--script", "/tmp/script.json"])
        copying = asyncio.create_task(self._copy_episode_while_running(environment))
        try:
            result = await environment.exec(shlex.join(command), env=env)
        finally:
            copying.cancel()
            with suppress(asyncio.CancelledError):
                await copying
        log = f"exit {result.return_code}\n{result.stdout or ''}{result.stderr or ''}"
        (self.logs_dir / "harness.txt").write_text(log)
        if result.return_code != 0:
            raise RuntimeError(
                f"harness failed (exit {result.return_code}); see harness.txt"
            )

    def _script_path(self) -> Path:
        if isinstance(self.script, dict):
            config = json.loads((self.logs_dir.parent / "config.json").read_text())
            return Path(self.script[Path(config["task"]["path"]).name])
        assert self.script is not None
        return Path(self.script)

    async def _copy_episode_while_running(self, environment: BaseEnvironment) -> None:
        """Harbor copies the logs at the end; this lets a run be watched before that."""
        with tempfile.TemporaryDirectory() as directory:
            copy = Path(directory) / "episode.jsonl"
            while True:
                await asyncio.sleep(SECONDS_BETWEEN_COPIES)
                with suppress(RuntimeError, OSError):  # no turn has finished yet
                    await environment.download_file("/logs/agent/episode.jsonl", copy)
                    (self.logs_dir / "episode.jsonl").write_bytes(copy.read_bytes())

    def populate_context_post_run(self, context: AgentContext) -> None:
        write_trajectory(
            self.logs_dir / "episode.jsonl",
            self.logs_dir,
            agent=Agent(
                name=self.name(), version=self.version(), model_name=self.model_name
            ),
            instruction=self.instruction,
        )
        path = self.logs_dir / "summary.json"
        if not path.exists():
            return
        summary = json.loads(path.read_text())
        context.n_input_tokens = summary["input_tokens"]
        context.n_cache_tokens = summary["cached_tokens"]
        context.n_output_tokens = summary["output_tokens"]
        context.cost_usd = summary["cost_usd"]
        context.metadata = {
            **(context.metadata or {}),
            **{key: summary[key] for key in ("stop", "turns", "providers")},
        }
