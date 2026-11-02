"""Reference solution: find the damaged-box ticket and triage it by policy."""

import anyio
from mcp import Client

URL = "http://mcp-server:8000/mcp"


async def main() -> None:
    async with Client(URL) as client:
        found = await client.call_tool("search_tickets", {"text": "crushed"})
        assert found.structured_content is not None
        tickets = found.structured_content["tickets"]
        assert len(tickets) == 1, tickets
        result = await client.call_tool(
            "update_ticket",
            {"ticket_id": tickets[0]["id"], "category": "shipping", "priority": "high"},
        )
        print(result.content)
        assert not result.is_error


anyio.run(main)
