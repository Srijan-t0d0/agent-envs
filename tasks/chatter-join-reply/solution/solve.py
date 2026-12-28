"""Reference solution: reach the end state through the agent's own tools."""

import anyio
from mcp import Client

CALLS = [
    (
        "join_channel",
        {"channel": "C0000RND"},
    ),
    (
        "post_message",
        {
            "channel": "C0000RND",
            "text": "Count me in too.",
            "thread_ts": "1793439000.000100",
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
