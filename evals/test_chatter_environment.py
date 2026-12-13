import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from chatter_environment import ChatterEnvironment
from harbor.models.trial.config import (
    AgentConfig,
    EnvironmentConfig,
    TaskConfig,
    TrialConfig,
)
from harbor.trial.trial import Trial

IMAGE = "sha256:" + "a" * 64
IDENT = "1" * 32
TASK = Path(__file__).resolve().parents[1] / "tasks/chatter-post"


class ChatterEnvironmentTest(unittest.IsolatedAsyncioTestCase):
    async def test_real_harbor_trial_with_mocked_owned_world(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            seen = []

            async def attempt(runtime, *, external_agent, attempt_id, **kwargs):
                artifacts = runtime / attempt_id / "agent"
                artifacts.mkdir(parents=True)
                await external_agent("http://127.0.0.1:12345/", artifacts)
                seen.append(json.loads((artifacts / "summary.json").read_text()))
                return {"grade": True, "cleanup": {"status": "complete"}}

            async def agent_run(agent, instruction, environment, context):
                self.assertEqual(agent.url, "http://127.0.0.1:12345/")
                path = agent.logs_dir / "browser"
                path.mkdir(parents=True, exist_ok=True)
                (path / "summary.json").write_text(
                    '{"stop_reason":"done","decisions":1}'
                )

            config = TrialConfig(
                task=TaskConfig(path=TASK),
                trials_dir=root / "trials",
                agent=AgentConfig(
                    import_path="browser_agent:VisualAgent",
                    model_name="test/model",
                    kwargs={"cost_approved": True},
                ),
                environment=EnvironmentConfig(
                    import_path="chatter_environment:ChatterEnvironment",
                    kwargs={
                        "postgres_image": IMAGE,
                        "frontend": str(root),
                        "runtime_root": str(root / "worlds"),
                        "attempt_id": IDENT,
                    },
                ),
            )
            with (
                patch("chatter_environment.run_attempt", attempt),
                patch("browser_agent.VisualAgent.run", agent_run),
            ):
                trial = await Trial.create(config)
                result = await trial.run()
            assert result.verifier_result is not None
            self.assertEqual(result.verifier_result.rewards, {"reward": 1.0})
            self.assertEqual(seen, [{"stop_reason": "done", "decisions": 1}])

    async def test_cancellation_awaits_owned_cleanup(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            finished = asyncio.Event()

            async def attempt(runtime, *, external_agent, **kwargs):
                artifacts = runtime / IDENT / "agent"
                artifacts.mkdir(parents=True)
                try:
                    await external_agent("http://127.0.0.1:12345/", artifacts)
                finally:
                    await asyncio.sleep(0)
                    finished.set()

            from harbor.models.task.config import EnvironmentConfig as TaskEnvironment
            from harbor.models.trial.paths import TrialPaths

            paths = TrialPaths(root / "trial")
            paths.mkdir()
            env = ChatterEnvironment(
                environment_dir=TASK / "environment",
                environment_name="post",
                session_id="test",
                trial_paths=paths,
                task_env_config=TaskEnvironment(),
                postgres_image=IMAGE,
                frontend=str(root),
                runtime_root=str(root / "worlds"),
                attempt_id=IDENT,
            )
            with patch("chatter_environment.run_attempt", attempt):
                await env.start(False)
                await env.stop(True)
            self.assertTrue(finished.is_set())
            with self.assertRaises(ValueError):
                await env.exec("touch /tmp/unsafe")

    async def test_copy_journals_and_summary(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            env = object.__new__(ChatterEnvironment)
            from harbor.models.trial.paths import TrialPaths

            env.trial_paths = TrialPaths(root / "trial")
            env.trial_paths.mkdir()
            env.attempt_id = IDENT
            env.code_image = IMAGE
            env.ready, env.release = asyncio.Event(), asyncio.Event()
            prefix = f"rollout-{IDENT}-code"
            agent = env.trial_paths.agent_dir
            (agent / "browser").mkdir()
            (agent / "browser" / "summary.json").write_text("{}")
            for name, key in (
                ("code-resources.json", "prefix"),
                ("code-sandbox.json", "name"),
            ):
                (agent / name).write_text(json.dumps({key: prefix, "image": IMAGE}))
            artifacts = root / "owned" / "agent"
            artifacts.parent.mkdir()
            env.release.set()
            await env._agent("http://127.0.0.1:12345/", artifacts)
            self.assertTrue((artifacts / "summary.json").exists())
            self.assertTrue((artifacts.parent / "code-sandbox.json").exists())
            self.assertTrue((artifacts.parent / "code-resources.json").exists())

    async def test_owned_deadline_waits_for_harbor_agent_before_copy(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            env = object.__new__(ChatterEnvironment)
            from harbor.models.trial.paths import TrialPaths

            env.trial_paths = TrialPaths(root / "trial")
            env.trial_paths.mkdir()
            env.attempt_id, env.code_image = IDENT, IMAGE
            env.ready, env.release = asyncio.Event(), asyncio.Event()
            artifacts = root / "owned" / "agent"
            artifacts.parent.mkdir()
            callback = asyncio.create_task(
                env._agent("http://127.0.0.1:12345/", artifacts)
            )
            await env.ready.wait()
            callback.cancel()
            await asyncio.sleep(0)
            self.assertFalse(callback.done())
            self.assertFalse(artifacts.exists())
            browser = env.trial_paths.agent_dir / "browser"
            browser.mkdir()
            (browser / "summary.json").write_text('{"stop_reason":"done"}')
            env.release.set()
            with self.assertRaises(asyncio.CancelledError):
                await callback
            self.assertTrue((artifacts / "summary.json").exists())

    async def test_mcp_manifest_and_task_scenarios(self):
        with tempfile.TemporaryDirectory() as directory:
            env = object.__new__(ChatterEnvironment)
            env.mode, env.url = "mcp", "http://127.0.0.1:2345/mcp"
            target = Path(directory) / "task.json"
            await env.download_file("/tmp/mcp-task.json", target)
            self.assertEqual(json.loads(target.read_text()), {"url": env.url})
            with self.assertRaises(ValueError):
                await env.download_file("/tmp/browser-task.json", target)
        root = TASK.parent
        for task, scenario in (
            ("chatter-post", "post-v1"),
            ("chatter-thread-reply", "thread-reply-v1"),
            ("chatter-react", "react-v1"),
        ):
            with tempfile.TemporaryDirectory() as directory:
                trial = TrialConfig(
                    task=TaskConfig(path=root / task),
                    trials_dir=Path(directory),
                    agent=AgentConfig(
                        import_path="mcp_agent:McpAgent",
                        model_name="scripted",
                        kwargs={"provider": "scripted", "script": str(TASK / "task.toml")},
                    ),
                    environment=EnvironmentConfig(
                        import_path="chatter_environment:ChatterEnvironment",
                        kwargs={
                            "postgres_image": IMAGE,
                            "frontend": directory,
                            "runtime_root": directory,
                            "mode": "mcp",
                        },
                    ),
                )
                with patch("browser_agent.load_script", lambda path: []):
                    created = await Trial.create(trial)
                self.assertEqual(created.agent_environment.scenario, scenario)
        with self.assertRaises(ValueError):
            ChatterEnvironment.__init__(object.__new__(ChatterEnvironment),
                                        postgres_image=IMAGE, frontend="/", runtime_root="/",
                                        mode="desktop")

    async def test_reward_requires_clean_cleanup(self):
        env = object.__new__(ChatterEnvironment)
        env.release = asyncio.Event()
        env._validate_journals = lambda: None

        async def result():
            return {"grade": True, "cleanup": {"status": "failed"}}

        env.attempt = asyncio.create_task(result())
        await env.exec("(/tests/test.sh) > /logs/verifier/test-stdout.txt 2>&1")
        self.assertEqual(env.reward, 0)

    async def test_bad_journal_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            env = object.__new__(ChatterEnvironment)
            env.attempt_id = IDENT
            env.code_image = IMAGE
            from harbor.models.trial.paths import TrialPaths

            env.trial_paths = TrialPaths(Path(directory))
            env.trial_paths.mkdir()
            (env.trial_paths.agent_dir / "code-sandbox.json").write_text(
                json.dumps({"name": "wrong", "image": IMAGE})
            )
            with self.assertRaisesRegex(ValueError, "identity mismatch"):
                env._validate_journals()
