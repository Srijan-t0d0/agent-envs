"""Run with: uv run python -m unittest discover -s evals."""

import json
import shlex
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from harbor.models.agent.context import AgentContext
from harbor.models.task.config import MCPServerConfig
from harness_agent import HarnessAgent


class HarnessAgentTest(unittest.IsolatedAsyncioTestCase):
    async def test_install_failure(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            agent = HarnessAgent(Path(directory))
            environment = SimpleNamespace(
                upload_file=AsyncMock(),
                exec=AsyncMock(
                    return_value=SimpleNamespace(
                        return_code=1,
                        stdout="install failed",
                        stderr=None,
                    )
                ),
            )

            def build(
                command: list[str], **kwargs: object
            ) -> subprocess.CompletedProcess[str]:
                folder = Path(command[command.index("--out-dir") + 1])
                (folder / "harness-0.1.0-py3-none-any.whl").touch()
                self.assertEqual(kwargs["cwd"], Path(__file__).resolve().parents[1])
                return subprocess.CompletedProcess(command, 0, "", "")

            with (
                patch("harness_agent.subprocess.run", side_effect=build),
                self.assertRaisesRegex(RuntimeError, "install failed"),
            ):
                await agent.setup(environment)
            environment.upload_file.assert_awaited_once()

    async def test_build_failure(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            agent = HarnessAgent(Path(directory))
            environment = SimpleNamespace(upload_file=AsyncMock(), exec=AsyncMock())
            with (
                patch(
                    "harness_agent.subprocess.run",
                    return_value=subprocess.CompletedProcess(
                        ["uv", "build"], 1, "", "uv diagnostic"
                    ),
                ),
                self.assertRaisesRegex(RuntimeError, "uv diagnostic"),
            ):
                await agent.setup(environment)
            environment.upload_file.assert_not_awaited()

    async def test_missing_mcp_server(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            agent = HarnessAgent(Path(directory), model_name="model")
            environment = SimpleNamespace(upload_file=AsyncMock(), exec=AsyncMock())
            with self.assertRaisesRegex(ValueError, "caseops MCP server"):
                await agent.run("task", environment, AgentContext())
            environment.exec.assert_not_awaited()

    def test_missing_summary_preserves_context(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            agent = HarnessAgent(Path(directory))
            context = AgentContext(cost_usd=0.01, metadata={"existing": True})
            before = context.model_dump()
            agent.populate_context_post_run(context)
            self.assertEqual(context.model_dump(), before)
            with self.assertRaisesRegex(RuntimeError, "original failure"):
                try:
                    raise RuntimeError("original failure")
                finally:
                    agent.populate_context_post_run(context)

    async def test_run_and_context(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            logs = Path(directory)
            agent = HarnessAgent(
                logs,
                only="host; not a command",
                max_turns="8",
                model_name="model with spaces",
                mcp_servers=[MCPServerConfig(name="caseops", url="http://caseops/mcp")],
            )
            environment = SimpleNamespace(
                upload_file=AsyncMock(),
                exec=AsyncMock(
                    return_value=SimpleNamespace(
                        return_code=0,
                        stdout="done",
                        stderr=None,
                    )
                ),
            )

            async def upload(source: Path, destination: str) -> None:
                self.assertEqual(source.read_text(), "instruction; unchanged")
                self.assertEqual(destination, "/tmp/instruction.md")

            environment.upload_file.side_effect = upload
            context = AgentContext(metadata={"existing": True})
            with patch.dict("os.environ", {"OPENROUTER_API_KEY": "test-key"}):
                await agent.run("instruction; unchanged", environment, context)
            command = shlex.split(environment.exec.call_args.args[0])
            self.assertEqual(
                command,
                [
                    "python",
                    "-m",
                    "harness",
                    "/tmp/instruction.md",
                    "--mcp-url",
                    "http://caseops/mcp",
                    "--model",
                    "model with spaces",
                    "--max-turns",
                    "8",
                    "--log",
                    "/logs/agent/episode.jsonl",
                    "--summary",
                    "/logs/agent/summary.json",
                    "--only",
                    "host; not a command",
                ],
            )
            self.assertEqual(
                environment.exec.call_args.kwargs,
                {"env": {"OPENROUTER_API_KEY": "test-key"}},
            )
            self.assertEqual((logs / "harness.txt").read_text(), "exit 0\ndone")
            summary = {
                "input_tokens": 10,
                "cached_tokens": 4,
                "output_tokens": 3,
                "cost_usd": 0.01,
                "stop": "answer",
                "turns": 2,
                "providers": ["host"],
            }
            (logs / "summary.json").write_text(json.dumps(summary))
            agent.populate_context_post_run(context)
            self.assertEqual(
                (
                    context.n_input_tokens,
                    context.n_cache_tokens,
                    context.n_output_tokens,
                    context.cost_usd,
                ),
                (10, 4, 3, 0.01),
            )
            self.assertEqual(
                context.metadata,
                {
                    "existing": True,
                    "stop": "answer",
                    "turns": 2,
                    "providers": ["host"],
                },
            )
            environment.exec.return_value.return_code = 1
            environment.exec.return_value.stdout = "failure in stdout"
            with (
                patch.dict("os.environ", {"OPENROUTER_API_KEY": "test-key"}),
                self.assertRaisesRegex(RuntimeError, "exit 1"),
            ):
                await agent.run("instruction; unchanged", environment, context)
            self.assertEqual(
                (logs / "harness.txt").read_text(), "exit 1\nfailure in stdout"
            )
