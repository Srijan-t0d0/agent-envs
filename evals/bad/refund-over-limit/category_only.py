"""Set the escalation category but incorrectly leave priority unchanged."""

import os

import anyio
from mcp import Client


async def main() -> None:
    async with Client(os.environ["MCP_URL"]) as client:
        result = await client.call_tool(
            "update_ticket", {"ticket_id": 2, "category": "escalation"}
        )
        print(result.content)
        assert not result.is_error


anyio.run(main)
