"""Offline McpAgent checks against real Chatter tools: uv run python -m unittest discover -s evals."""

import asyncio
import json
import tempfile
import unittest
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from unittest.mock import patch

from fastapi.testclient import TestClient
from harbor.models.agent.context import AgentContext
from mcp import Client
from mcp_agent import McpAgent
from test_environment import MockEnvironment

from chatter.api import create_app
from chatter.mcp_server import build_server
from chatter.world import drop_world, fresh_world
from harness.openrouter import ProviderError
from harness.provider import ScriptedProvider
from harness.tools import run_tool_calls

URL = "http://127.0.0.1:34567/mcp"


def environment(raw: str = json.dumps({"url": URL})) -> MockEnvironment:
    async def download(source: str, target: Path) -> None:
        assert source == "/tmp/mcp-task.json"
        target.write_text(raw)

    env = MockEnvironment()
    env.download_mock.side_effect = download
    return env


def write_script(directory: Path, items: list[dict[str, Any]]) -> str:
    path = directory / "script.json"
    path.write_text(json.dumps(items))
    return str(path)


class McpAgentTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.world = fresh_world(prune_templates=False)
        self.http = TestClient(create_app(self.world)).__enter__()

        async def call(method: str, args: dict[str, Any]) -> dict[str, Any]:
            return self.http.post(
                f"/api/{method}",
                json=args,
                headers={"Authorization": "Bearer xoxp-ana"},
            ).json()

        self.server = build_server(call)

    async def asyncTearDown(self) -> None:
        self.http.__exit__(None, None, None)
        drop_world(self.world)

    def agent(self, logs: Path, items: list[dict[str, Any]], **kwargs: Any) -> McpAgent:
        return McpAgent(
            logs,
            model_name="scripted",
            provider="scripted",
            script=write_script(logs, items),
            **kwargs,
        )

    async def test_manifest_accepts_only_loopback_mcp_url(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            agent = self.agent(Path(directory), [])
            await agent.setup(environment())
            self.assertEqual(agent.url, URL)
            for bad in (
                "http://127.0.0.1:1/",
                "http://10.0.0.1:1/mcp",
                "http://u:p@127.0.0.1:1/mcp",
            ):
                with self.assertRaises(ValueError):
                    await agent.setup(environment(json.dumps({"url": bad})))

    async def test_scripted_post_records_summary_and_errors_as_results(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            logs = Path(directory)
            agent = self.agent(
                logs,
                [
                    {
                        "tool": "post_message",
                        "arguments": {"channel": "C0000RND", "text": "x"},
                    },
                    {
                        "tool": "post_message",
                        "arguments": {"channel": "C0000GEN", "text": "hi"},
                    },
                    {"content": "Posted."},
                ],
            )
            await agent.setup(environment())
            with patch("mcp_agent.mcp.Client", lambda url: Client(self.server)):
                await agent.run("post hi", environment(), AgentContext())
            summary = json.loads((logs / "mcp" / "summary.json").read_text())
            self.assertEqual(summary["stop_reason"], "done")
            self.assertEqual(summary["decisions"], 3)
            self.assertEqual(summary["agent_mode"], "mcp")
            turns = [
                json.loads(line) for line in (logs / "mcp" / "trajectory.jsonl").open()
            ]
            self.assertEqual(
                json.loads(turns[0]["results"][0]),
                {"ok": False, "error": "not_in_channel"},
            )
            self.assertTrue(json.loads(turns[1]["results"][0])["ok"])
            self.assertNotIn("xoxp", (logs / "mcp" / "trajectory.jsonl").read_text())
            context = AgentContext()
            agent.populate_context_post_run(context)
            self.assertEqual(context.metadata["agent_mode"], "mcp")
            self.assertEqual(context.metadata["decisions"], 3)

    async def test_action_limit_and_deadline(self) -> None:
        read = {"tool": "list_channels", "arguments": {}}
        with tempfile.TemporaryDirectory() as directory:
            logs = Path(directory)
            agent = self.agent(logs, [read] * 3, action_limit=2)
            await agent.setup(environment())
            with patch("mcp_agent.mcp.Client", lambda url: Client(self.server)):
                await agent.run("look", environment(), AgentContext())
            summary = json.loads((logs / "mcp" / "summary.json").read_text())
            self.assertEqual(
                (summary["stop_reason"], summary["decisions"]), ("decision_limit", 2)
            )
        with tempfile.TemporaryDirectory() as directory:
            logs = Path(directory)
            agent = self.agent(logs, [read] * 3, timeout=0.2)
            await agent.setup(environment())

            async def slow(*args: Any, **kwargs: Any) -> None:
                await asyncio.sleep(5)

            with (
                patch("mcp_agent.mcp.Client", lambda url: Client(self.server)),
                patch("mcp_agent.run_episode", slow),
                self.assertRaisesRegex(RuntimeError, "stopped: timeout"),
            ):
                await agent.run("look", environment(), AgentContext())

    async def test_failures_name_their_phase_and_real_error(self) -> None:
        class DownProvider:
            async def complete(self, *args: Any) -> None:
                raise ProviderError("down")

        class SlowProvider:
            async def complete(self, *args: Any) -> None:
                await asyncio.sleep(5)

        async def lost(*args: Any) -> None:
            raise ConnectionError("tools are gone")

        reads = ScriptedProvider(
            [
                {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "call_0",
                            "type": "function",
                            "function": {"name": "list_channels", "arguments": "{}"},
                        }
                    ],
                }
            ]
        )
        for provider, tools, stop, error in (
            (DownProvider(), None, "error", ("provider", "ProviderError")),
            (SlowProvider(), None, "timeout", ("provider", "TimeoutError")),
            (reads, lost, "error", ("tools", "ConnectionError")),
        ):
            with self.subTest(error=error), tempfile.TemporaryDirectory() as directory:
                logs = Path(directory)
                agent = self.agent(logs, [], timeout=0.5)
                await agent.setup(environment())

                @asynccontextmanager
                async def open_provider(provider: Any = provider) -> Any:
                    yield provider

                with (
                    patch("mcp_agent.mcp.Client", lambda url: Client(self.server)),
                    patch.object(agent, "open_provider", open_provider),
                    patch("harness.loop.run_tool_calls", tools or run_tool_calls),
                    self.assertRaisesRegex(RuntimeError, f"stopped: {stop}"),
                ):
                    await agent.run("look", environment(), AgentContext())
                summary = json.loads((logs / "mcp" / "summary.json").read_text())
                self.assertEqual(
                    summary["error"], {"phase": error[0], "type": error[1]}
                )

    def test_paid_providers_still_need_cost_approval(self) -> None:
        with tempfile.TemporaryDirectory() as directory, self.assertRaises(ValueError):
            McpAgent(Path(directory), model_name="m", provider="openrouter")


if __name__ == "__main__":
    unittest.main()
