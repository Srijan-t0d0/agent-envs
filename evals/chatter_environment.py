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
import re
import shutil
import sys
from pathlib import Path
from typing import Any

from browser_agent import trial_attempt_id
from harbor.models.trial.config import TrialConfig
from host_environment import HostEnvironment

from chatter_rollout.attempt import run_attempt
from chatter_rollout.options import AttemptOptions
from chatter_rollout.scenario import BY_TASK

MODES = {"visual", "browser_code", "mcp"}
AGENT_MODES = {
    "browser_agent:VisualAgent": "visual",
    "browser_agent:BrowserCodeAgent": "browser_code",
    "mcp_agent:McpAgent": "mcp",
    "nop": "visual",
    "oracle": "visual",
}


class ChatterEnvironment(HostEnvironment):
    manifest_served = False  # an agent was given the URL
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
        self.url = None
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
            await self.wait_released()
        finally:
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

    async def start(self, force_build: bool) -> None:
        self.mode = self._agent_mode()
        self.attempt = asyncio.create_task(
            run_attempt(
                AttemptOptions(
                    root=self.runtime_root,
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
        )
        if not await self.wait_ready():
            result = await self.attempt
            raise RuntimeError(f"Chatter setup failed: {result.get('primary')}")

    async def download_file(self, source_path, target_path):
        manifest = (
            "/tmp/mcp-task.json" if self.mode == "mcp" else "/tmp/browser-task.json"
        )
        if source_path != manifest or self.url is None:
            await super().download_file(source_path, target_path)
            return
        self.manifest_served = True
        Path(target_path).write_text(json.dumps({"url": self.url}))

    async def run_solution(self, timeout_sec: int | None) -> int:
        if self.url is None:
            raise RuntimeError("environment not ready")
        assert self.solution is not None
        self.oracle_exit = await self._run_script(
            self.solution,
            self.trial_paths.agent_dir / "oracle",
            {"CHATTER_API": self.url.rstrip("/")},
            self.trial_paths.agent_dir / "oracle.txt",
            timeout_sec,
        )
        return self.oracle_exit

    def check_before_grading(self) -> None:
        self._validate_journals()

    def grading_env(self, result: dict[str, Any], reward: Path) -> dict[str, str]:
        return {
            "CHATTER_PYTHON": sys.executable,
            "CHATTER_ATTEMPT": str(Path(result["artifacts"]).resolve()),
            "CHATTER_REWARD": str(reward),
        }
