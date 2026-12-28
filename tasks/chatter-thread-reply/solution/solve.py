"""Reference solution: reach the end state through the agent's own tools."""

import anyio
from mcp import Client

CALLS = [
    (
        "post_message",
        {
            "channel": "C0000GEN",
            "text": "See you at 10:30.",
            "thread_ts": "1793444400.000200",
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
