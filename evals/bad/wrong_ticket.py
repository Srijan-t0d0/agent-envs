"""Triage the wrong ticket, leaving ticket 7 unchanged."""

import os

import anyio
from mcp import Client


async def main() -> None:
    async with Client(os.environ["MCP_URL"]) as client:
        result = await client.call_tool(
            "update_ticket",
            {"ticket_id": 1, "category": "shipping", "priority": "high"},
        )
        print(result.content)
        assert not result.is_error


anyio.run(main)
