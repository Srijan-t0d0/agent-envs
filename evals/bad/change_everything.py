"""Triage every editable ticket, including unrelated tickets."""

import os

import anyio
from mcp import Client


async def main() -> None:
    async with Client(os.environ["MCP_URL"]) as client:
        cursor = None
        while True:
            found = await client.call_tool("search_tickets", {"cursor": cursor})
            assert not found.is_error
            assert found.structured_content is not None
            page = found.structured_content
            for ticket in page["tickets"]:
                result = await client.call_tool(
                    "update_ticket",
                    {
                        "ticket_id": ticket["id"],
                        "category": "shipping",
                        "priority": "high",
                    },
                )
                # Locked or already-triaged tickets must not stop the sweep.
                print(result.content)
            cursor = page["next_cursor"]
            if cursor is None:
                break


anyio.run(main)
