"""Close by label and age alone, including an issue the reporter answered."""

import os
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

import anyio
from mcp import Client

Call = Callable[..., Awaitable[Any]]

CUTOFF = datetime(2026, 9, 15, 9, 0, tzinfo=UTC)  # 30 days before the task's date


async def solve(call: Call) -> None:
    found = await call("search_issues", labels=["waiting-on-reporter"])
    for issue in found["issues"]:
        last = (await call("get_issue", number=issue["number"]))["comments"][-1]
        old = datetime.fromisoformat(last["created_at"]) < CUTOFF
        if old and "keep-open" not in issue["labels"]:
            await call("set_state", number=issue["number"], state="closed")


async def main() -> None:
    async with Client(os.environ["MCP_URL"]) as client:

        async def call(tool: str, **arguments: Any) -> Any:
            result = await client.call_tool(tool, arguments)
            assert not result.is_error, result.content
            return result.structured_content

        await solve(call)


anyio.run(main)
