"""Run one agent against a started world. The engine runs this as a process of its own.

A separate process can be stopped for certain, together with any browser it opened. It
is told only its attempt's folder; everything else is in that folder's settings.json.

The loops are the ones Harbor's agents in evals/ use, from packages/harness.
"""

import argparse
import asyncio
import json
import os
import signal
import subprocess
import sys
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from harness.desktop import Executor, RunInside, docker_exec
from harness.evidence import save
from harness.model_client import SERVICES, open_provider, pinned
from harness.model_server import open_model_server, server_key
from harness.provider import Message, Provider, ScriptedProvider, load_script
from rollout_engine.docker_world import DockerWorld
from rollout_engine.evidence.agent_log import log_kept_copied
from rollout_engine.evidence.steps import Step, step_timed
from rollout_engine.kubernetes_world import KubernetesWorld
from rollout_engine.open_world import open_world
from rollout_engine.settings import AgentSettings, ClusterSettings
from rollout_engine.task import MAIN, load_task

REPOSITORY = Path(__file__).resolve().parents[4]
# Endings the agent itself caused. Anything else says nothing about the agent.
FINISHED = {
    *("done", "finish", "answer"),
    *("decision_limit", "action_limit", "max_turns", "protocol_error"),
}
# The model gave no reply: an outage or a refusal by its server.
MODEL_FAILED = {"model_error", "provider_error"}


def primary_outcome(stop_reason: str) -> str:
    if stop_reason in FINISHED:
        return "completed"
    return "model_error" if stop_reason in MODEL_FAILED else "agent_error"


class World:
    """What an agent needs to know about its attempt."""

    def __init__(self, folder: Path) -> None:
        settings = json.loads((folder / "settings.json").read_text())
        self.ident: str = settings["attempt_id"]
        self.task = load_task(Path(settings["task"]))
        self.agent = AgentSettings.read(settings["agent"])
        self.folder = folder
        self.logs = folder / "agent"
        self.services = open_world(
            self.ident, self.task, folder, ClusterSettings.read(settings["cluster"])
        )

    @property
    def script(self) -> Path:
        script = self.agent.script_for(self.task.name)
        if script is None:
            raise ValueError(f"no script for {self.task.name}")
        return script

    @asynccontextmanager
    async def provider(self) -> AsyncGenerator[Provider]:
        if self.agent.script is not None:
            yield ScriptedProvider(load_script(self.script))
            return
        if self.agent.model_server is not None:
            async with open_model_server(
                self.agent.model_server, timeout=self.agent.provider_timeout
            ) as provider:
                yield provider
            return
        service = self.agent.provider
        assert self.agent.model is not None
        async with open_provider(
            self.agent.model,
            os.environ[SERVICES[service].key_name],
            name=service,
            routing=pinned(self.agent.only),
            timeout=self.agent.provider_timeout,
        ) as provider:
            yield provider

    async def run_inside(self, *command: str, env: dict[str, str]) -> int:
        """Run a program in the agent's container; its output goes to agent/output.txt."""
        return await self.services.run_inside(
            MAIN, *command, output=self.logs / "output.txt", env=env
        )

    async def copy_in(self, source: Path, target: str) -> None:
        await self.services.copy_in(MAIN, source, target)

    async def copy_out(self, source: str, target: Path) -> None:
        await self.services.copy_out(MAIN, source, target)


async def solution(world: World) -> Message:
    """The task's own reference solution, which must earn the reward."""
    await world.copy_in(world.task.path / "solution", "/solution")
    code = await world.run_inside("bash", "/solution/solve.sh", env={})
    return {"stop_reason": "done" if code == 0 else "script_failed"}


async def nothing(world: World) -> Message:
    """No action at all, which must not earn the reward."""
    return {"stop_reason": "done"}


async def python(world: World) -> Message:
    """A fixed Python script in the agent's container."""
    # The whole folder, so that a task's scripts can share a module.
    await world.copy_in(world.script.parent, "/tmp/agent_scripts")
    code = await world.run_inside(
        *("python", f"/tmp/agent_scripts/{world.script.name}"),
        env={"MCP_URL": world.task.tools_url or ""},
    )
    return {"stop_reason": "done" if code == 0 else "script_failed"}


async def tools(world: World) -> Message:
    """The MCP loop. It runs in the agent's container, which alone reaches the tools."""
    if world.task.tools_url is None:
        raise ValueError("the task offers no tools")
    wheels = world.folder / "wheel"
    build = ["uv", "build", "--package", "harness", "--wheel", "--out-dir", str(wheels)]
    with step_timed(world.folder, Step.BUILD_HARNESS):
        await asyncio.to_thread(subprocess.run, build, cwd=REPOSITORY, check=True)
    (wheel,) = wheels.glob("harness-*.whl")
    with step_timed(world.folder, Step.COPY_HARNESS):
        await world.copy_in(wheel, f"/tmp/{wheel.name}")
    with step_timed(world.folder, Step.INSTALL_HARNESS):
        if await world.run_inside(
            *("python", "-m", "pip", "install", f"/tmp/{wheel.name}"), env={}
        ):
            raise RuntimeError("the harness could not be installed")
    with step_timed(world.folder, Step.COPY_HARNESS):
        await world.copy_in(world.task.path / "instruction.md", "/tmp/instruction.md")
        if world.agent.script is not None:
            await world.copy_in(world.script, "/tmp/script.json")
    server = world.agent.model_server
    model = server.model if server else world.agent.model or "scripted"
    command = [
        *("python", "-m", "harness", "/tmp/instruction.md"),
        *("--mcp-url", world.task.tools_url),
        *("--model", model),
        *("--max-turns", str(world.agent.action_limit)),
        *("--log", "/tmp/agent/episode.jsonl"),
        *("--summary", "/tmp/agent/summary.json"),
    ]
    env = {}
    if world.agent.script is not None:
        command += ["--script", "/tmp/script.json"]
    elif server is not None:
        command += ["--model-url", server.url]
        command += ["--record-tokens"] if server.record_tokens else []
        env = server_key()
    else:
        env["OPENROUTER_API_KEY"] = os.environ["OPENROUTER_API_KEY"]
        if world.agent.only:
            command += ["--only", world.agent.only]
    async with log_kept_copied(
        world.services, "/tmp/agent/episode.jsonl", world.logs / "episode.jsonl"
    ):
        code = await world.run_inside(*command, env=env)
    await world.copy_out("/tmp/agent/.", world.logs)
    summary: Message = json.loads((world.logs / "summary.json").read_text())
    if summary["error"] is not None:
        return {"stop_reason": "model_error", "error": summary["error"]}
    if code != 0:
        raise RuntimeError("the agent loop failed; see agent/output.txt")
    return {**summary, "stop_reason": summary["stop"]}


async def visual(world: World) -> Message:
    """Screenshots, mouse and keyboard in a browser on this machine."""
    from harness.visual import run_visual

    async with (
        world.provider() as provider,
        world.services.service_opened("app", 8080) as url,
    ):
        return await run_visual(
            provider,
            world.task.instruction,
            url,
            world.logs / "browser",
            action_limit=world.agent.action_limit,
            timeout=world.agent.timeout,
            provider_timeout=world.agent.provider_timeout,
        )


async def browser_code(world: World) -> Message:
    """The model's own Python drives a browser, inside a microVM with no network."""
    from harness.browser_code import run_browser_code
    from harness.loopback_runtime import LoopbackContainer

    assert world.agent.image is not None
    async with (
        world.provider() as provider,
        world.services.service_opened("app", 8080) as url,
    ):
        runtime = LoopbackContainer(
            world.agent.image,
            url,
            f"rollout-{world.ident}-code",
            journal=world.folder / "code-resources.json",
        )
        return await run_browser_code(
            provider,
            world.task.instruction,
            runtime.target,
            world.logs / "browser",
            image=world.agent.image,
            runtime=runtime,
            action_limit=world.agent.action_limit,
            timeout=world.agent.timeout,
            provider_timeout=world.agent.provider_timeout,
            capture_final=False,
        )


async def desktop(world: World) -> Message:
    """Screenshots, mouse and keyboard on the task's Linux desktop."""
    if isinstance(world.services, KubernetesWorld):
        async with world.services.desktop_opened() as run_inside:
            return await drive_desktop(world, MAIN, run_inside)
    assert isinstance(world.services, DockerWorld)
    return await drive_desktop(world, await world.services.container(MAIN), docker_exec)


async def drive_desktop(world: World, main: str, run_inside: RunInside) -> Message:
    from harness.desktop_agent import FULL, FULL_ONE_ACTION, run_desktop_agent
    from harness.desktop_client import TaskDesktop

    folder = world.logs / "desktop"
    folder.mkdir()
    executor = Executor(
        main, world.ident, folder, operation_timeout=20, run_inside=run_inside
    )
    target = TaskDesktop(executor, folder)
    await target.check()
    async with world.provider() as provider:
        return await run_desktop_agent(
            provider,
            world.task.instruction,
            target,
            b"",
            frame="pixels",
            surface=FULL if world.agent.batch_actions else FULL_ONE_ACTION,
            action_limit=world.agent.action_limit,
            timeout=world.agent.timeout,
            provider_timeout=world.agent.provider_timeout,
        )


AGENTS = {
    agent.__name__: agent
    for agent in (solution, nothing, python, tools, visual, browser_code, desktop)
}


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="the attempt's folder")
    world = World(parser.parse_args().folder)
    task = asyncio.current_task()
    assert task is not None
    asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, task.cancel)
    world.logs.mkdir()
    summary: dict[str, Any] = await AGENTS[world.agent.kind](world)
    outcome = {
        "outcome": primary_outcome(summary["stop_reason"]),
        **{
            key: summary.get(key)
            for key in ("stop_reason", "error", "usage", "cost_usd", "cleanup_errors")
        },
    }
    save(world.logs / "outcome.json", outcome)
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
