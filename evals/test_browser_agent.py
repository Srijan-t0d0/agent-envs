"""Offline adapter checks: uv run python -m unittest discover -s evals."""

import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from browser_agent import BrowserCodeAgent, VisualAgent
from harbor.environments.base import BaseEnvironment
from harbor.models.agent.context import AgentContext
from test_environment import MockEnvironment

IMAGE = "sha256:" + "a" * 64
URL = "http://127.0.0.1:34567/"


def environment(raw: str = json.dumps({"url": URL})) -> MockEnvironment:
    async def download(source: str, target: Path) -> None:
        assert source == "/tmp/browser-task.json"
        target.write_text(raw)

    env = MockEnvironment()
    env.download_mock.side_effect = download
    return env


class BrowserAgentTest(unittest.IsolatedAsyncioTestCase):
    def test_configuration(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            logs = Path(directory)
            for cls in (VisualAgent, BrowserCodeAgent):
                for approval in (False, "false", "yes", ""):
                    with (
                        self.subTest(cls=cls, approval=approval),
                        self.assertRaisesRegex(ValueError, "cost_approved"),
                    ):
                        cls(logs, model_name="model", cost_approved=approval)
            with self.assertRaisesRegex(ValueError, "model_name"):
                VisualAgent(logs, cost_approved=True)
            with self.assertRaisesRegex(ValueError, "gateway image"):
                BrowserCodeAgent(logs, model_name="model", cost_approved=True)
            for name, value in (
                ("action_limit", "0"),
                ("timeout", "nan"),
                ("provider_timeout", "inf"),
                ("operation_timeout", "0"),
                ("execution_timeout", "-1"),
            ):
                with self.subTest(name=name), self.assertRaises(ValueError):
                    VisualAgent(
                        logs,
                        model_name="model",
                        cost_approved=True,
                        **{name: value},
                    )

    async def test_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            agent = VisualAgent(Path(directory), model_name="model", cost_approved=True)
            for raw in (
                "x" * 4097,
                "not JSON",
                "[]",
                '{"url":"http://127.0.0.1:1/", "url":"http://127.0.0.1:2/"}',
                json.dumps({"url": URL, "image": "untrusted"}),
                json.dumps({"url": 3}),
                *(
                    json.dumps({"url": url})
                    for url in (
                        "http://example.com:80/",
                        "http://localhost:8000/",
                        "http://127.0.0.1/",
                        "http://127.0.0.1:0/",
                        "http://user:pass@127.0.0.1:8000/",
                        URL + "path",
                        URL + "?secret=x",
                        URL + "#fragment",
                        "http://127.0.0.1:99999/",
                    )
                ),
            ):
                with self.subTest(raw=raw[:100]), self.assertRaises(ValueError):
                    await agent.setup(environment(raw))
            env = environment()
            env.download_mock.side_effect = FileNotFoundError()
            with self.assertRaisesRegex(RuntimeError, "publish"):
                await agent.setup(env)
            await agent.setup(environment())
            self.assertEqual(agent.url, URL)

    async def test_modes_reuse_runners_without_exposing_keys_to_environment(
        self,
    ) -> None:
        for cls, module, stop in (
            (VisualAgent, "harness.visual.run_visual", "done"),
            (BrowserCodeAgent, "harness.browser_code.run_browser_code", "finish"),
        ):
            with self.subTest(cls=cls), tempfile.TemporaryDirectory() as directory:
                logs = Path(directory)
                agent = cls(
                    logs,
                    model_name="model",
                    cost_approved="true",
                    only="provider",
                    image=IMAGE,
                    action_limit="8",
                    timeout="90",
                    extra_env={"OPENROUTER_API_KEY": "test-key"},
                )
                env = environment()
                with self.assertRaisesRegex(RuntimeError, "setup"):
                    await agent.run("task", env, AgentContext())
                await agent.setup(env)
                summary = {"stop_reason": stop, "decisions": 2, "cleanup_errors": []}
                runner = AsyncMock(return_value=summary)
                with patch(module, runner):
                    await agent.run("instruction; unchanged", env, AgentContext())
                args, kwargs = runner.call_args
                provider = args[0]
                self.assertEqual(provider.model, "model")
                self.assertEqual(
                    provider.http.headers["Authorization"], "Bearer test-key"
                )
                self.assertEqual(
                    provider.routing,
                    {"only": ["provider"], "allow_fallbacks": False},
                )
                self.assertEqual(args[1], "instruction; unchanged")
                self.assertEqual(args[3], logs / "browser")
                self.assertEqual(kwargs["action_limit"], 8)
                self.assertEqual(kwargs["timeout"], 90)
                if cls is VisualAgent:
                    self.assertEqual(args[2], URL)
                    self.assertEqual(kwargs["operation_timeout"], 5)
                else:
                    runtime = kwargs["runtime"]
                    self.assertEqual(args[2], runtime.target)
                    self.assertEqual(runtime.backend, URL.rstrip("/"))
                    self.assertEqual(kwargs["image"], IMAGE)
                    self.assertEqual(runtime.journal, logs / "code-resources.json")
                    self.assertEqual(kwargs["execution_timeout"], 10)
                    self.assertIs(kwargs["capture_final"], False)
                self.assertEqual(agent.extra_env, {})  # Harbor cannot inject host keys.
                scope = MockEnvironment()
                with BaseEnvironment.scoped_exec_env(scope, agent.extra_env):
                    self.assertIsNone(BaseEnvironment._merge_env(scope, None))
                env.download_mock.assert_awaited_once()
                env.exec_mock.assert_not_awaited()
                env.upload_mock.assert_not_awaited()
                runner.return_value = {**summary, "stop_reason": "timeout"}
                with (
                    patch(module, runner),
                    self.assertRaisesRegex(RuntimeError, "stopped: timeout"),
                ):
                    await agent.run("task", env, AgentContext())
                runner.return_value = {**summary, "cleanup_errors": ["failure"]}
                with (
                    patch(module, runner),
                    self.assertRaisesRegex(RuntimeError, "cleanup failed"),
                ):
                    await agent.run("task", env, AgentContext())
                runner.side_effect = asyncio.CancelledError()
                with patch(module, runner), self.assertRaises(asyncio.CancelledError):
                    await agent.run("task", env, AgentContext())

    async def test_code_uses_supplied_container_prefix(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            prefix = "rollout-" + "b" * 32 + "-code"
            agent = BrowserCodeAgent(
                Path(directory),
                model_name="model",
                cost_approved=True,
                image=IMAGE,
                container_prefix=prefix,
                extra_env={"OPENROUTER_API_KEY": "test-key"},
            )
            env = environment()
            await agent.setup(env)
            runner = AsyncMock(
                return_value={"stop_reason": "finish", "cleanup_errors": []}
            )
            with patch("harness.browser_code.run_browser_code", runner):
                await agent.run("task", env, AgentContext())
            self.assertEqual(runner.call_args.kwargs["runtime"].prefix, prefix)
            self.assertEqual(
                json.loads((Path(directory) / "code-resources.json").read_text())[
                    "prefix"
                ],
                prefix,
            )

    async def test_openai_host_only(self) -> None:
        from harness.openai import OpenAIProvider

        with tempfile.TemporaryDirectory() as directory:
            logs = Path(directory)
            for kwargs in (
                {"provider": "unknown"},
                {"provider": "openai", "only": "host"},
            ):
                with self.assertRaises(ValueError):
                    VisualAgent(
                        logs, model_name="gpt-6-luna", cost_approved=True, **kwargs
                    )
            agent = VisualAgent(
                logs,
                model_name="gpt-6-luna",
                cost_approved=True,
                provider="openai",
                extra_env={"OPENAI_API_KEY": "test-openai"},
            )
            env = environment()
            await agent.setup(env)
            runner = AsyncMock(
                return_value={"stop_reason": "done", "cleanup_errors": []}
            )
            with patch("harness.visual.run_visual", runner):
                await agent.run("task", env, AgentContext())
            provider = runner.call_args.args[0]
            self.assertIsInstance(provider, OpenAIProvider)
            self.assertEqual(str(provider.http.base_url), "https://api.openai.com/v1/")
            self.assertEqual(
                provider.http.headers["Authorization"], "Bearer test-openai"
            )
            self.assertEqual(agent.extra_env, {})
            env.exec_mock.assert_not_awaited()
            env.upload_mock.assert_not_awaited()

    async def test_missing_key(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            agent = VisualAgent(Path(directory), model_name="model", cost_approved=True)
            await agent.setup(environment())
            with (
                patch.dict("os.environ", {}, clear=True),
                self.assertRaisesRegex(ValueError, "OPENROUTER_API_KEY"),
            ):
                await agent.run("task", environment(), AgentContext())

    def test_accounting_after_failure_or_cancellation(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            logs = Path(directory)
            agent = VisualAgent(logs, model_name="model", cost_approved=True)
            context = AgentContext(metadata={"existing": True})
            before = context.model_dump()
            agent.populate_context_post_run(context)
            self.assertEqual(context.model_dump(), before)
            (logs / "browser").mkdir()
            path = logs / "browser" / "summary.json"
            path.write_text('{"stop_reason":')
            agent.populate_context_post_run(context)
            self.assertEqual(context.model_dump(), before)
            usage = {
                "prompt_tokens": 10,
                "completion_tokens": 3,
                "prompt_tokens_details": {"cached_tokens": 4},
            }
            summary = {
                "stop_reason": "cancelled",
                "decisions": 2,
                "usage": [usage, usage],
                "cost_usd": 0.02,
            }
            path.write_text(json.dumps(summary))
            agent.populate_context_post_run(context)
            self.assertEqual(context.n_input_tokens, 20)
            self.assertEqual(context.n_output_tokens, 6)
            self.assertEqual(context.n_cache_tokens, 8)
            self.assertEqual(context.cost_usd, 0.02)
            self.assertEqual(
                context.metadata,
                {
                    "existing": True,
                    "agent_mode": "visual",
                    "stop_reason": "cancelled",
                    "decisions": 2,
                },
            )
            for usage_rows in (None, [None], [usage, None], [{}]):
                path.write_text(
                    json.dumps({**summary, "usage": usage_rows, "cost_usd": None})
                )
                context = AgentContext()
                agent.populate_context_post_run(context)
                self.assertIsNone(context.n_input_tokens)
                self.assertIsNone(context.n_output_tokens)
                self.assertIsNone(context.n_cache_tokens)
                self.assertIsNone(context.cost_usd)
