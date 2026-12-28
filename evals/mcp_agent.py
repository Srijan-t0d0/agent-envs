"""Host-side Harbor adapter: a model calls Chatter's MCP tools directly.

The task publishes /tmp/mcp-task.json: {"url": "http://127.0.0.1:PORT/mcp"}.
The MCP server holds no credential the model can see; the environment's app
acts as the task's user. Configuration, providers and accounting are shared
with the browser modes; the loop is the existing harness run_episode.
"""

import asyncio
import json
import math
import time
from pathlib import Path
from typing import Any

import mcp
from browser_agent import BrowserAgent

from harness.loop import run_episode
from harness.provider import Message, Provider


class PhaseProvider:
    """Passes calls on, and knows whether a failure came from the model or a tool."""

    def __init__(self, provider: Provider) -> None:
        self.provider = provider
        self.calls: list[Message] = getattr(provider, "calls", [])
        self.phase = "setup"

    async def complete(self, messages: list[Message], tools: list[Message]) -> Message:
        self.phase = "provider"
        reply = await self.provider.complete(messages, tools)
        self.phase = "tools"
        return reply


def root_error(error: BaseException) -> BaseException:
    """The MCP client's task groups wrap whatever is raised inside them."""
    while isinstance(error, BaseExceptionGroup) and len(error.exceptions) == 1:
        error = error.exceptions[0]
    return error


class McpAgent(BrowserAgent):
    mode = "mcp"
    manifest = "/tmp/mcp-task.json"
    artifacts_name = "mcp"
    url_paths = frozenset({"/mcp"})

    @staticmethod
    def name() -> str:
        return "harness-mcp"

    async def run_mode(
        self, provider: Any, instruction: str, url: str, artifacts: Path
    ) -> Message:
        artifacts.mkdir(parents=True, exist_ok=False)
        log = artifacts / "trajectory.jsonl"
        log.touch()
        start = time.monotonic()
        summary: Message = {
            "agent_mode": "mcp",
            "stop_reason": None,
            "decisions": 0,
            "model": self.model_name,
            "provider_class": type(provider).__name__,
            "routing": getattr(provider, "routing", None),
            "usage": None,
            "cost_usd": None,
            "cleanup_errors": [],
            "limits": {
                "decisions": self.action_limit,
                "seconds": self.timeout,
                "tool_seconds": self.operation_timeout,
            },
        }
        tracked = PhaseProvider(provider)
        calls_start = len(getattr(provider, "calls", []))
        try:
            async with asyncio.timeout(self.timeout):
                async with mcp.Client(url) as client:
                    episode = await run_episode(
                        tracked,
                        client,
                        instruction,
                        log_path=log,
                        max_turns=self.action_limit,
                        timeout=self.operation_timeout,
                    )
            summary["stop_reason"] = (
                "done" if episode.stop == "answer" else "decision_limit"
            )
            summary["answer"] = episode.answer
        except TimeoutError:
            summary["stop_reason"] = "timeout"
            summary["error"] = {"phase": tracked.phase, "type": "TimeoutError"}
        except asyncio.CancelledError:
            summary["stop_reason"] = "cancelled"
            raise
        except Exception as error:  # noqa: BLE001 - recorded, then reported by run()
            summary["stop_reason"] = "error"
            summary["error"] = {
                "phase": tracked.phase,
                "type": type(root_error(error)).__name__,
            }
        finally:
            # A decision is one model reply, whether or not it called tools.
            summary["decisions"] = sum(1 for _ in log.open())
            telemetry = [
                {"provider": call.get("provider"), "usage": call.get("usage") or None}
                for call in getattr(provider, "calls", [])[calls_start:]
            ]
            summary["provider_calls"] = telemetry
            usage = [call["usage"] for call in telemetry]
            summary["usage"] = usage or None
            costs = [u.get("cost") if isinstance(u, dict) else None for u in usage]
            known = [
                c
                for c in costs
                if isinstance(c, (int, float))
                and not isinstance(c, bool)
                and math.isfinite(c)
            ]
            # As in visual mode, a total only when every model call has a known cost.
            if costs and len(known) == len(costs) == summary["decisions"]:
                summary["cost_usd"] = sum(known)
            summary["duration_seconds"] = time.monotonic() - start
            (artifacts / "summary.json").write_text(
                json.dumps(summary, indent=2, allow_nan=False) + "\n"
            )
        return summary
