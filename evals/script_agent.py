"""A Harbor agent that runs a fixed Python script inside the agent container.

Used to check that a task's verifier rejects known-bad behaviour, without
paying for a model. Example:

    PYTHONPATH=evals harbor run -p tasks/triage-damaged-box \
        -a script_agent:ScriptAgent --ak script=$PWD/evals/bad/triage-damaged-box/wrong_ticket.py
"""

import json
from pathlib import Path
from typing import Any

from harbor.agents.base import BaseAgent
from harbor.agents.capabilities import AgentCapabilities
from harbor.environments.base import BaseEnvironment
from harbor.models.agent.context import AgentContext


class ScriptAgent(BaseAgent):
    # Harbor refuses agents without this when a task declares MCP servers.
    capabilities = AgentCapabilities(mcp_servers=True)

    def __init__(
        self, logs_dir: Path, script: str | dict[str, str], **kwargs: Any
    ) -> None:
        """Take one script, or in a job over several tasks, one per task directory."""
        super().__init__(logs_dir=logs_dir, **kwargs)
        self.script = script

    @staticmethod
    def name() -> str:
        return "script"

    def version(self) -> str:
        return "1.0"

    async def setup(self, environment: BaseEnvironment) -> None:
        pass

    async def run(
        self, instruction: str, environment: BaseEnvironment, context: AgentContext
    ) -> None:
        # Harbor passes the task's [[environment.mcp_servers]] to every agent.
        (server,) = self.mcp_servers
        script = self.script
        if isinstance(script, dict):
            config = json.loads((self.logs_dir.parent / "config.json").read_text())
            script = script[Path(config["task"]["path"]).name]
        # The whole folder, so that a task's scripts can share a module.
        await environment.upload_dir(Path(script).parent, "/tmp/agent_scripts")
        result = await environment.exec(
            f"python /tmp/agent_scripts/{Path(script).name}",
            env={"MCP_URL": server.url or ""},
        )
        log = f"exit {result.return_code}\n{result.stdout or ''}{result.stderr or ''}"
        (self.logs_dir / "script.txt").write_text(log)
