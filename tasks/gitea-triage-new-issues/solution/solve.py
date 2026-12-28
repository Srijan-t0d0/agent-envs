"""Reference solution: triage every new issue in a Gitea repository by its written policy."""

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


async def main() -> None:
    async with Client("http://mcp-server:8000/mcp") as client:

        async def call(tool: str, **arguments: Any) -> Any:
            result = await client.call_tool(tool, arguments)
            assert not result.is_error, result.content
            return result.structured_content

        await solve(call)


anyio.run(main)
