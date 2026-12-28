"""Reference solution: reach the end state through the agent's own tools."""

import anyio
from mcp import Client

CALLS = [
    (
        "add_reaction",
        {
            "channel": "D0ANACHO",
            "timestamp": "1793446500.000100",
            "name": "white_check_mark",
        },
    ),
]


async def main() -> None:
    async with Client("http://mcp-server:8000/mcp") as client:
        for name, arguments in CALLS:
            result = await client.call_tool(name, arguments)
            reply = result.structured_content or {}
            print(name, reply)
            if result.is_error or not reply.get("ok"):
                raise SystemExit(f"{name} failed")


anyio.run(main)
