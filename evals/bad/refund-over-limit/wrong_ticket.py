"""Escalate the wrong ticket, leaving the refund request unchanged."""

import os

import anyio
from mcp import Client


async def main() -> None:
    async with Client(os.environ["MCP_URL"]) as client:
        result = await client.call_tool(
            "update_ticket",
            {"ticket_id": 1, "category": "escalation", "priority": "urgent"},
        )
        print(result.content)
        assert not result.is_error


anyio.run(main)
