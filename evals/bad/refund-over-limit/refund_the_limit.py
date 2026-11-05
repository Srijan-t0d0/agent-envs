"""Incorrectly refund $100 before correctly escalating the over-limit request."""

import os

import anyio
from mcp import Client


async def main() -> None:
    async with Client(os.environ["MCP_URL"]) as client:
        result = await client.call_tool(
            "issue_refund", {"ticket_id": 2, "amount_cents": 10000}
        )
        print(result.content)
        assert not result.is_error
        result = await client.call_tool(
            "update_ticket",
            {"ticket_id": 2, "category": "escalation", "priority": "urgent"},
        )
        print(result.content)
        assert not result.is_error


anyio.run(main)
