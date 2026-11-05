"""Escalate correctly but touch and revert an unrelated ticket."""

import os

import anyio
from mcp import Client


async def main() -> None:
    async with Client(os.environ["MCP_URL"]) as client:
        for changes in (
            {"ticket_id": 2, "category": "escalation", "priority": "urgent"},
            {"ticket_id": 1, "priority": "high"},
            {"ticket_id": 1, "priority": "normal"},
        ):
            result = await client.call_tool("update_ticket", changes)
            print(result.content)
            assert not result.is_error


anyio.run(main)
