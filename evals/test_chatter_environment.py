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
POST = {
    "channel_id": "C0000GEN",
    "ts": 1,
    "user_id": "U0000ANA",
    "text": "Owned synthetic rollout message.",
    "thread_ts": None,
    "subtype": None,
    "deleted": False,
    "broadcast": False,
    "blocks": None,
    "edited_ts": None,
    "old_value": None,
    "new_value": None,
}


def fake_attempt(
    runtime: Path, attempt_id: str, *, posted: bool, cleanup: str = "complete"
) -> dict:
    """Saved snapshots of a post-v1 attempt, as run_attempt leaves them."""
    path = runtime / attempt_id
    path.mkdir(parents=True, exist_ok=True)
    empty = {"version": 1, "tables": {}, "messages": [], "rows": {}, "drafts": {}}
    receipt = {"scenario": "post-v1", "cleanup": {"status": cleanup}}
    (path / "attempt.json").write_text(json.dumps(receipt))
    (path / "baseline.json").write_text(json.dumps(empty))
    final = {**empty, "messages": [POST] if posted else []}
    (path / "final-state.json").write_text(json.dumps(final))
    return {**receipt, "grade": posted, "artifacts": str(path)}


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
                return fake_attempt(runtime, attempt_id, posted=True)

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
            ("chatter-join-reply", "join-reply-v1"),
            ("chatter-dm-react", "dm-react-v1"),
            ("chatter-busy-react", "busy-react-v1"),
        ):
            with tempfile.TemporaryDirectory() as directory:
                trial = TrialConfig(
                    task=TaskConfig(path=root / task),
                    trials_dir=Path(directory),
                    agent=AgentConfig(
                        import_path="mcp_agent:McpAgent",
                        model_name="scripted",
                        kwargs={
                            "provider": "scripted",
                            "script": str(TASK / "task.toml"),
                        },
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
            ChatterEnvironment.__init__(
                object.__new__(ChatterEnvironment),
                postgres_image=IMAGE,
                frontend="/",
                runtime_root="/",
                mode="desktop",
            )

    async def test_verifier_runs_only_the_task_test_sh(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            env = bare_environment(root)
            env._validate_journals = lambda: None
            run = "(/tests/test.sh) > /logs/verifier/test-stdout.txt 2>&1"
            with self.assertRaises(ValueError):  # nothing uploaded yet
                await env.exec(run)
            other = root / "other"
            other.mkdir()
            (other / "test.sh").write_text("#!/bin/sh\necho 1 > /tmp/reward\n")
            with self.assertRaisesRegex(ValueError, "does not match"):
                await env.upload_dir(other, "/tests")
            await env.upload_dir(TASK / "tests", "/tests")
            for cleanup, posted, reward in (
                ("complete", True, "1"),
                ("complete", False, "0"),
                ("failed", True, None),
            ):
                result = fake_attempt(
                    root / "worlds", IDENT, posted=posted, cleanup=cleanup
                )

                async def done(result=result):
                    return result

                env.attempt = asyncio.create_task(done())
                await env.exec(
                    "rm -f -- /logs/verifier/reward.txt /logs/verifier/reward.json"
                )
                exit_code = 1 if reward is None else 0
                self.assertEqual((await env.exec(run)).return_code, exit_code)
                out = root / f"verifier-{cleanup}-{posted}"
                await env.download_dir("/logs/verifier", out)
                if reward is None:
                    self.assertFalse((out / "reward.txt").exists())
                else:
                    self.assertEqual((out / "reward.txt").read_text(), reward)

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


def bare_environment(root: Path, task: Path = TASK) -> ChatterEnvironment:
    from harbor.models.trial.paths import TrialPaths

    env = object.__new__(ChatterEnvironment)
    env.trial_paths = TrialPaths(root / "trial")
    env.trial_paths.mkdir()
    env.environment_dir = task / "environment"
    env.attempt_id, env.code_image = IDENT, IMAGE
    env.ready, env.release = asyncio.Event(), asyncio.Event()
    return env


class StockAgentTest(unittest.IsolatedAsyncioTestCase):
    async def test_solution_must_match_the_task(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            env = bare_environment(root)
            await env.upload_dir(TASK / "solution", "/solution")
            self.assertEqual(env.solution, (TASK / "solution/solve.sh").read_bytes())
            other = root / "other"
            other.mkdir()
            (other / "solve.sh").write_text("#!/bin/sh\nrm -rf /tmp/x\n")
            with self.assertRaisesRegex(ValueError, "does not match"):
                await env.upload_dir(other, "/solution")
            with self.assertRaises(ValueError):
                await env.upload_dir(TASK / "solution", "/elsewhere")

    async def test_oracle_runs_only_the_verified_script(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            env = bare_environment(root)
            env.url = "http://127.0.0.1:12345/"
            with self.assertRaises(ValueError):  # nothing uploaded yet
                await env.exec("(/solution/solve.sh) > /logs/agent/oracle.txt 2>&1")
            env.solution = (
                b'echo "api=$CHATTER_API token=${CHATTER_TEST_TOKEN:-}"; exit 3\n'
            )
            await env.exec("chmod +x /solution/solve.sh")
            result = await env.exec(
                "(/solution/solve.sh) > /logs/agent/oracle.txt 2>&1"
            )
            self.assertEqual(result.return_code, 3)
            log = (env.trial_paths.agent_dir / "oracle.txt").read_text()
            self.assertEqual(log, "api=http://127.0.0.1:12345 token=\n")
            with self.assertRaises(ValueError):
                await env.exec("/solution/solve.sh")
            artifacts = root / "owned" / "agent"
            env.release.set()
            await env._agent(env.url, artifacts)
            summary = json.loads((artifacts / "summary.json").read_text())
            self.assertEqual(
                (summary["provider_class"], summary["stop_reason"]),
                ("harbor-oracle", "error"),
            )

    async def test_oracle_timeout_kills_the_script(self):
        with tempfile.TemporaryDirectory() as directory:
            env = bare_environment(Path(directory))
            env.url = "http://127.0.0.1:12345/"
            env.solution = b"sleep 30\n"
            result = await env.exec(
                "(/solution/solve.sh) > /logs/agent/oracle.txt 2>&1", timeout_sec=1
            )
            self.assertEqual(result.return_code, 124)

    async def test_no_stock_summary_once_a_manifest_was_served(self):
        """An agent that had the URL and left no summary stays unconfirmed."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            env = bare_environment(root)
            env.mode, env.url = "mcp", "http://127.0.0.1:2345/mcp"
            await env.download_file("/tmp/mcp-task.json", root / "task.json")
            artifacts = root / "owned" / "agent"
            env.release.set()
            await env._agent(env.url, artifacts)
            self.assertFalse((artifacts / "summary.json").exists())
