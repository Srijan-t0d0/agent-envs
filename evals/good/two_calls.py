"""Triage ticket 7 with two independent updates."""

import os

import anyio
from mcp import Client


async def main() -> None:
    async with Client(os.environ["MCP_URL"]) as client:
        for fields in ({"category": "shipping"}, {"priority": "high"}):
            result = await client.call_tool("update_ticket", {"ticket_id": 7, **fields})
            print(result.content)
            assert not result.is_error


anyio.run(main)
