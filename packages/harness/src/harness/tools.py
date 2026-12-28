"""Run MCP tools concurrently, returning tool failures as text."""

import asyncio
import time
from dataclasses import dataclass
from typing import Any

import mcp


@dataclass
class ToolResult:
    text: str
    seconds: float


# Convert one MCP invocation, timeout or failure into a model-readable text result.
async def run_one(
    client: mcp.Client, name: str, arguments: dict[str, Any], timeout: float
) -> ToolResult:
    start = time.monotonic()
    try:
        async with asyncio.timeout(timeout):
            result = await client.call_tool(name, arguments)
            text = "\n".join(x.text for x in result.content if x.type == "text")
            if result.is_error:
                text = f"error: {text}"
    except TimeoutError:
        text = f"error: Tool took more than {timeout}s"
    except Exception as error:  # noqa: BLE001 - tool failures must not stop the episode.
        text = f"error: {name} failed: {error!r}"
    return ToolResult(text, time.monotonic() - start)


# MCP mode permits concurrency; gather preserves input order despite different completion times.
async def run_tool_calls(
    client: mcp.Client, calls: list[tuple[str, dict[str, Any]]], timeout: float
) -> list[ToolResult]:
    return await asyncio.gather(
        *(run_one(client, name, arguments, timeout) for name, arguments in calls)
    )
