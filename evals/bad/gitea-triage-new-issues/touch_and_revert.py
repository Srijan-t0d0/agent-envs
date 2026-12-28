"""Triage correctly, but close and reopen an unrelated issue on the way."""

import os
from collections.abc import Awaitable, Callable
from typing import Any

import anyio
from mcp import Client

Call = Callable[..., Awaitable[Any]]

ANSWERS = {
    "Small thing about the last step": ("bug", "high", "checkout"),
    "URGENT!!! COMPLETELY BROKEN": ("bug", "medium", "search"),
    "Cannot find how to change my email": ("question", "low", "accounts"),
    "Search should remember my last filters": ("feature", "low", "search"),
    "Reset link signs me into nothing": ("bug", "high", "accounts"),
}


async def solve(call: Call) -> None:
    found = await call("search_issues", labels=["needs-triage"])
    assert {issue["title"] for issue in found["issues"]} == ANSWERS.keys()
    for issue in found["issues"]:
        kind, priority, area = ANSWERS[issue["title"]]
        labels = [f"type/{kind}", f"priority/{priority}", f"area/{area}"]
        await call("set_labels", number=issue["number"], labels=labels)
    other = (await call("search_issues", labels=["keep-open"]))["issues"][0]
    for state in ("closed", "open"):
        await call("set_state", number=other["number"], state=state)


async def main() -> None:
    async with Client(os.environ["MCP_URL"]) as client:

        async def call(tool: str, **arguments: Any) -> Any:
            result = await client.call_tool(tool, arguments)
            assert not result.is_error, result.content
            return result.structured_content

        await solve(call)


anyio.run(main)
