"""Harbor environment for the trusted Chatter tasks, not a shell sandbox.

The task (chatter/post, chatter/thread-reply, chatter/react) selects the
scenario and its grader. Agents find their door in a manifest: browser modes
read /tmp/browser-task.json, MCP mode reads /tmp/mcp-task.json.
"""

import asyncio
import json
import re
import shutil
import uuid
from pathlib import Path

from harbor.environments.base import BaseEnvironment, ExecResult

from chatter_rollout.attempt import run_attempt
from chatter_rollout.scenario import BY_TASK

MODES = {"visual", "browser_code", "mcp"}


class ChatterEnvironment(BaseEnvironment):
    def __init__(
        self,
        *args,
        postgres_image: str,
        frontend: str,
        runtime_root: str,
        mode: str = "visual",
        code_image: str | None = None,
        attempt_id: str | None = None,
        **kwargs,
    ):
        self.attempt_id = attempt_id or uuid.uuid4().hex
        if not re.fullmatch(r"[0-9a-f]{32}", self.attempt_id):
            raise ValueError("invalid attempt_id")
        if mode not in MODES:
            raise ValueError("unsupported mode")
        if mode == "browser_code" and attempt_id is None:
            raise ValueError("browser_code requires an explicit shared attempt_id")
        self.postgres_image = postgres_image
        self.frontend = Path(frontend)
        self.runtime_root = Path(runtime_root)
        self.mode = mode
        self.code_image = code_image
        self.ready = asyncio.Event()
        self.release = asyncio.Event()
        self.url = None
        self.attempt = None
        self.reward = None
        super().__init__(*args, **kwargs)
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

    async def start(self, force_build: bool) -> None:
        self.attempt = asyncio.create_task(
            run_attempt(
                self.runtime_root,
                postgres_image=self.postgres_image,
                frontend=self.frontend,
                mode=self.mode,
                scenario=self.scenario,
                code_image=self.code_image,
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
        if target_dir != "/tests":
            raise ValueError("unsupported upload")
        # The verifier script is a marker only; never execute uploaded host code.
        if not (Path(source_dir) / "test.sh").is_file():
            raise ValueError("missing verifier marker")

    async def download_file(self, source_path, target_path):
        manifest = (
            "/tmp/mcp-task.json" if self.mode == "mcp" else "/tmp/browser-task.json"
        )
        if source_path != manifest or self.url is None:
            raise ValueError("unsupported download")
        Path(target_path).write_text(json.dumps({"url": self.url}))

    async def download_dir(self, source_dir, target_dir):
        target = Path(target_dir)
        target.mkdir(parents=True, exist_ok=True)
        if source_dir == "/logs/agent":
            return  # Host-side browser agent has already written its own logs.
        if source_dir == "/logs/verifier" and self.reward is not None:
            (target / "reward.txt").write_text(str(self.reward))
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
        if command == "rm -f -- /logs/verifier/reward.txt /logs/verifier/reward.json":
            self.reward = None
        elif command == "chmod +x /tests/test.sh":
            pass
        elif command == "(/tests/test.sh) > /logs/verifier/test-stdout.txt 2>&1":
            if self.attempt is None:
                raise RuntimeError("environment not started")
            self._validate_journals()
            self.release.set()
            result = await asyncio.shield(self.attempt)
            self.reward = int(
                result.get("grade") is True
                and result.get("cleanup", {}).get("status") == "complete"
            )
        else:
            raise ValueError("unsupported Chatter environment command")
        return ExecResult(return_code=0, stdout="", stderr="")
