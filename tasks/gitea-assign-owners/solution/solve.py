"""Reference solution: assign unowned urgent bugs, allowing for people who are away."""

from collections.abc import Awaitable, Callable
from typing import Any

import anyio
from mcp import Client

Call = Callable[..., Awaitable[Any]]

# docs/OWNERS.md on 15 October: tomas is away, ines is back.
ON_DUTY = {"area/checkout": "yuki", "area/search": "ines", "area/accounts": "dev"}


async def solve(call: Call) -> None:
    found = await call("search_issues", labels=["type/bug", "priority/high"])
    for issue in found["issues"]:
        if not issue["assignees"]:
            (area,) = ON_DUTY.keys() & set(issue["labels"])
            await call(
                "set_assignees", number=issue["number"], assignees=[ON_DUTY[area]]
            )


async def main() -> None:
    async with Client("http://mcp-server:8000/mcp") as client:

        async def call(tool: str, **arguments: Any) -> Any:
            result = await client.call_tool(tool, arguments)
            assert not result.is_error, result.content
            return result.structured_content

        await solve(call)


anyio.run(main)
