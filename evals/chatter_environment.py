"""Harbor environment for the trusted Chatter tasks, not a shell sandbox.

The task directory selects the scenario. Agents find their door in a manifest:
browser modes read /tmp/browser-task.json, MCP mode reads /tmp/mcp-task.json.
The door (mode) follows the trial's agent, read from the trial's config.json,
so one Harbor job can mix agents; an explicit mode must agree with it. The
attempt id derives from the trial name, the same way BrowserCodeAgent derives
its sandbox prefix.

Two task scripts run on the host, each only if it matches the task's own file
byte for byte, with a minimal environment and a time limit:
- tests/test.sh, Harbor's verifier. It runs after the attempt has stopped every
  writer, saved its SQL snapshots and cleaned up, and writes reward.txt.
- solution/solve.sh, for Harbor's oracle agent, with CHATTER_API set to the
  attempt's app (which adds Ana's credential).

Stock agents (nop, oracle) never fetch a manifest and leave no agent summary;
the environment writes it for them, and runs them in visual mode.
"""

import asyncio
import json
import os
import re
import shutil
import signal
import sys
from pathlib import Path

from browser_agent import trial_attempt_id
from harbor.environments.base import BaseEnvironment, ExecResult
from harbor.models.trial.config import TrialConfig

from chatter_rollout.attempt import run_attempt
from chatter_rollout.scenario import BY_TASK

MODES = {"visual", "browser_code", "mcp"}
SOLVE = "/solution/solve.sh"
ORACLE_LOG = "/logs/agent/oracle.txt"
ORACLE_CHMOD = f"chmod +x {SOLVE}"
ORACLE_RUN = f"({SOLVE}) > {ORACLE_LOG} 2>&1"
TEST_CHMOD = "chmod +x /tests/test.sh"
TEST_RUN = "(/tests/test.sh) > /logs/verifier/test-stdout.txt 2>&1"
REWARD_CLEAR = "rm -f -- /logs/verifier/reward.txt /logs/verifier/reward.json"
SCRIPT_TIMEOUT = 120
AGENT_MODES = {
    "browser_agent:VisualAgent": "visual",
    "browser_agent:BrowserCodeAgent": "browser_code",
    "mcp_agent:McpAgent": "mcp",
    "nop": "visual",
    "oracle": "visual",
}


class ChatterEnvironment(BaseEnvironment):
    manifest_served = False  # an agent was given the URL
    solution: bytes | None = None  # the task's verified solve.sh
    verifier: bytes | None = None  # the task's verified test.sh
    oracle_exit: int | None = None

    def __init__(
        self,
        *args,
        postgres_image: str,
        frontend: str,
        runtime_root: str,
        mode: str | None = None,
        code_image: str | None = None,
        attempt_id: str | None = None,
        **kwargs,
    ):
        if attempt_id is not None and not re.fullmatch(r"[0-9a-f]{32}", attempt_id):
            raise ValueError("invalid attempt_id")
        if mode is not None and mode not in MODES:
            raise ValueError("unsupported mode")
        self.postgres_image = postgres_image
        self.frontend = Path(frontend)
        self.runtime_root = Path(runtime_root)
        self.mode = mode
        self.code_image = code_image
        self.ready = asyncio.Event()
        self.release = asyncio.Event()
        self.url = None
        self.attempt = None
        super().__init__(*args, **kwargs)
        self.attempt_id = attempt_id or trial_attempt_id(
            self.trial_paths.trial_dir.name
        )
        scenario = BY_TASK.get(f"chatter-{self.environment_name}")
        if scenario is None:
            raise ValueError(f"no Chatter scenario for task {self.environment_name!r}")
        self.scenario = scenario.name

    @staticmethod
    def type() -> str:
        return "chatter-post"

    def _validate_definition(self):
        pass

    def _validate_journals(self) -> None:
        prefix = f"rollout-{self.attempt_id}-code"
        for name, key in (
            ("code-resources.json", "prefix"),
            ("code-sandbox.json", "name"),
        ):
            journal = self.trial_paths.agent_dir / name
            if journal.is_symlink():
                raise ValueError("journal must not be a symlink")
            if journal.is_file():
                data = json.loads(journal.read_text())
                if data.get(key) != prefix or data.get("image") != self.code_image:
                    raise ValueError(
                        "browser journal identity mismatch; operator recovery required"
                    )

    async def _agent(self, url: str, artifacts: Path) -> None:
        self.url = url
        self.ready.set()
        try:
            await self.release.wait()
        finally:
            # The owned deadline cannot stop Harbor's separate agent task. Harbor
            # releases us only after that task has ended (verification or teardown).
            released = asyncio.create_task(self.release.wait())
            while not released.done():
                try:
                    await asyncio.shield(released)
                except asyncio.CancelledError:
                    pass
            source = self.trial_paths.agent_dir
            for name in ("browser", "mcp"):
                if (source / name).is_dir():
                    shutil.copytree(source / name, artifacts, dirs_exist_ok=True)
            self._validate_journals()
            for name in ("code-resources.json", "code-sandbox.json"):
                journal = source / name
                if journal.is_file():
                    shutil.copyfile(journal, artifacts.parent / name)
            self._stock_summary(artifacts)

    def _stock_summary(self, artifacts: Path) -> None:
        """Summarize a stock agent's run: nothing, or a solve.sh run here.

        Only when no agent was ever given the URL. An agent that had the URL and
        left no summary keeps the attempt's unconfirmed-cleanup handling.
        """
        if self.manifest_served or (artifacts / "summary.json").exists():
            return
        oracle = self.oracle_exit is not None
        artifacts.mkdir(parents=True, exist_ok=True)
        (artifacts / "summary.json").write_text(
            json.dumps(
                {
                    "stop_reason": "done" if self.oracle_exit in (None, 0) else "error",
                    "error": None
                    if self.oracle_exit in (None, 0)
                    else f"solve.sh exited {self.oracle_exit}",
                    "provider_class": "harbor-oracle" if oracle else "harbor-stock",
                    "model": None,
                    "usage": None,
                    "cost_usd": None,
                    "cleanup_errors": [],
                }
            )
        )

    def _agent_mode(self) -> str:
        """The door for this trial's agent, from the trial's own config.json."""
        path = self.trial_paths.config_path
        derived = None
        if path.is_file():
            agent = TrialConfig.model_validate_json(path.read_text()).agent
            derived = AGENT_MODES.get(agent.import_path or agent.name or "")
            if derived is None and self.mode is None:
                raise ValueError("unknown agent: pass mode explicitly")
        if derived is not None and self.mode not in (None, derived):
            raise ValueError(f"mode {self.mode!r} does not match the agent ({derived})")
        return self.mode or derived or "visual"

    def _task_script(self, source_dir: str, relative: str) -> bytes:
        """The task's own script, if the uploaded copy matches it byte for byte."""
        expected = (self.environment_dir.parent / relative).read_bytes()
        name = Path(relative).name
        if (Path(source_dir) / name).read_bytes() != expected:
            raise ValueError(f"{name} does not match the task's {relative}")
        return expected

    async def _run_script(
        self,
        source: bytes,
        work: Path,
        env: dict[str, str],
        log: Path,
        timeout_sec: int | None,
    ) -> int:
        """Run a verified task script with /bin/sh; return its exit code (124 on timeout)."""
        work = work.resolve()  # the script runs with cwd=work
        work.mkdir(parents=True, exist_ok=True)
        script = work / "script.sh"
        script.write_bytes(source)
        process = await asyncio.create_subprocess_exec(
            "/bin/sh",
            str(script),
            cwd=work,
            env={"PATH": "/usr/bin:/bin", **env},
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            start_new_session=True,
        )
        output = b""
        try:
            async with asyncio.timeout(
                min(timeout_sec or SCRIPT_TIMEOUT, SCRIPT_TIMEOUT)
            ):
                output, _ = await process.communicate()
            code = process.returncode
            assert code is not None
        except TimeoutError:
            code = 124
        finally:
            if process.returncode is None:
                os.killpg(process.pid, signal.SIGKILL)
                await process.wait()
            log.write_bytes(output)
        return code

    @property
    def verifier_out(self) -> Path:
        """Where test.sh writes; download_dir hands it to Harbor."""
        return self.trial_paths.trial_dir / "chatter-verifier"

    async def start(self, force_build: bool) -> None:
        self.mode = self._agent_mode()
        self.attempt = asyncio.create_task(
            run_attempt(
                self.runtime_root,
                postgres_image=self.postgres_image,
                frontend=self.frontend,
                mode=self.mode,
                scenario=self.scenario,
                code_image=self.code_image if self.mode == "browser_code" else None,
                execution_timeout=300,
                attempt_id=self.attempt_id,
                external_agent=self._agent,
            )
        )
        ready = asyncio.create_task(self.ready.wait())
        try:
            done, _ = await asyncio.wait(
                (ready, self.attempt), return_when=asyncio.FIRST_COMPLETED
            )
            if self.attempt in done:
                result = await self.attempt
                raise RuntimeError(f"Chatter setup failed: {result.get('primary')}")
        finally:
            ready.cancel()
            await asyncio.gather(ready, return_exceptions=True)

    async def stop(self, delete: bool) -> None:
        if self.attempt is not None:
            self.release.set()
            if not self.attempt.done() and not self.ready.is_set():
                self.attempt.cancel()
            cancelled = False
            while not self.attempt.done():
                try:
                    await asyncio.shield(self.attempt)
                except asyncio.CancelledError:
                    cancelled = True
            if not self.attempt.cancelled():
                self.attempt.result()
            task = asyncio.current_task()
            if cancelled and task is not None and task.cancelling():
                raise asyncio.CancelledError

    async def upload_file(self, source_path, target_path) -> None:
        raise ValueError("unsupported upload")

    async def upload_dir(self, source_dir, target_dir):
        if target_dir == "/solution":
            self.solution = self._task_script(source_dir, "solution/solve.sh")
        elif target_dir == "/tests":
            self.verifier = self._task_script(source_dir, "tests/test.sh")
        else:
            raise ValueError("unsupported upload")

    async def download_file(self, source_path, target_path):
        manifest = (
            "/tmp/mcp-task.json" if self.mode == "mcp" else "/tmp/browser-task.json"
        )
        if source_path == ORACLE_LOG:
            log = self.trial_paths.agent_dir / "oracle.txt"
            if Path(target_path).resolve() != log.resolve():
                shutil.copyfile(log, target_path)
            return
        if source_path != manifest or self.url is None:
            raise ValueError("unsupported download")
        self.manifest_served = True
        Path(target_path).write_text(json.dumps({"url": self.url}))

    async def download_dir(self, source_dir, target_dir):
        target = Path(target_dir)
        target.mkdir(parents=True, exist_ok=True)
        if source_dir == "/logs/agent":
            return  # Host-side browser agent has already written its own logs.
        if source_dir == "/logs/verifier":
            for name in ("reward.txt", "test-stdout.txt"):
                if (self.verifier_out / name).is_file():
                    shutil.copyfile(self.verifier_out / name, target / name)
            return
        raise ValueError("unsupported download")

    async def exec(
        self,
        command: str,
        cwd: str | None = None,
        env: dict[str, str] | None = None,
        timeout_sec: int | None = None,
        user: str | int | None = None,
    ) -> ExecResult:
        if command == REWARD_CLEAR:
            (self.verifier_out / "reward.txt").unlink(missing_ok=True)
        elif (command == TEST_CHMOD and self.verifier is not None) or (
            command == ORACLE_CHMOD and self.solution is not None
        ):
            pass
        elif command == ORACLE_RUN and self.solution is not None:
            if self.url is None:
                raise RuntimeError("environment not ready")
            code = await self._run_script(
                self.solution,
                self.trial_paths.agent_dir / "oracle",
                {"CHATTER_API": self.url.rstrip("/")},
                self.trial_paths.agent_dir / "oracle.txt",
                timeout_sec,
            )
            self.oracle_exit = code
            return ExecResult(return_code=code, stdout="", stderr="")
        elif command == TEST_RUN and self.verifier is not None:
            if self.attempt is None:
                raise RuntimeError("environment not started")
            self._validate_journals()
            self.release.set()
            # Writers stopped, snapshots saved and cleanup done before grading.
            result = await asyncio.shield(self.attempt)
            self.verifier_out.mkdir(parents=True, exist_ok=True)
            code = await self._run_script(
                self.verifier,
                self.verifier_out / "work",
                {
                    "CHATTER_PYTHON": sys.executable,
                    "CHATTER_ATTEMPT": str(Path(result["artifacts"]).resolve()),
                    "CHATTER_REWARD": str((self.verifier_out / "reward.txt").resolve()),
                },
                self.verifier_out / "test-stdout.txt",
                timeout_sec,
            )
            return ExecResult(return_code=code, stdout="", stderr="")
        else:
            raise ValueError("unsupported Chatter environment command")
        return ExecResult(return_code=0, stdout="", stderr="")
