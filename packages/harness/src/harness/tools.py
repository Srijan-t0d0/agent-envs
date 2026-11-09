"""Run MCP tools concurrently, returning tool failures as text."""

import asyncio
from typing import Any

import mcp


# Convert one MCP invocation, timeout or failure into a model-readable text result.
async def run_one(
    client: mcp.Client, name: str, arguments: dict[str, Any], timeout: float
) -> str:
    try:
        async with asyncio.timeout(timeout):
            result = await client.call_tool(name, arguments)
            text = "\n".join(x.text for x in result.content if x.type == "text")
            return f"error: {text}" if result.is_error else text
    except TimeoutError:
        return f"error: Tool took more than {timeout}s"
    except Exception as error:  # noqa: BLE001 - tool failures must not stop the episode.
        return f"error: {name} failed: {error!r}"


# MCP mode permits concurrency; gather preserves input order despite different completion times.
async def run_tool_calls(
    client: mcp.Client, calls: list[tuple[str, dict[str, Any]]], timeout: float
) -> list[str]:
    return await asyncio.gather(
        *(run_one(client, name, arguments, timeout) for name, arguments in calls)
    )
