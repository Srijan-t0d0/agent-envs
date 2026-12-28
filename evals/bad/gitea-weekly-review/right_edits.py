"""Every edit the weekly review asks for. The scripts here each get one thing wrong."""

import os
from collections.abc import Awaitable, Callable
from typing import Any

import anyio
from mcp import Client

Call = Callable[..., Awaitable[Any]]

LABELS = {
    "Tiny remark about the final page": "bug high checkout",
    "THIS SHOP IS A JOKE!!!": "bug medium search",
    "Paying with points does not work": "bug high checkout",
    "Receipt from last year": "question low checkout",
    "Sign in with my fingerprint": "feature low accounts",
    "My delivery addresses are gone": "bug high accounts",
    "Choosing a brand gives an empty page": "bug medium search",
    # the reporter answered these
    "Wishlist order is not kept": "bug medium accounts",
    "Discount line looks odd": "bug high checkout",
    "Old searches are not listed": "question low search",
    "Gift note loses its line breaks": "bug medium checkout",
    "Filter panel flickers": "bug high search",
    # a duplicate showed that these are worse than they looked
    "Voucher message does not go away": "bug high checkout",
    "Sign-in page fills in the wrong name": "bug high accounts",
}
OLDER_ISSUE_OF_DUPLICATE = {
    "Locked out since I replaced my handset": "Sign-in refuses a new phone",
    "Total goes up at the end": "Shipping cost changes between cart and payment",
    "No results when I filter by maker": "Choosing a brand gives an empty page",
    "Little message in the way": "Voucher message does not go away",
    "Someone else's name at the door": "Sign-in page fills in the wrong name",
}
STALE = (
    "Zoom on product photos jumps",
    "Receipt opens as a blank page",
    "Suggestions cover the search button",
)
ASSIGNEES = {
    "Charged but no order": "yuki",
    "Filter panel flickers": "ines",
    "Search history of another customer appears": "ines",
    # tomas and dev are away, and by now yuki and ines have three each
    "Discount line looks odd": "mara",
    "Voucher message does not go away": "mara",
    "Sign-in refuses a new phone": "mara",
    "Saved search alerts were deleted": "mara",
    "Card form rejects every card": "mara",
    "Tiny remark about the final page": "mara",
    "Paying with points does not work": "mara",
    "My delivery addresses are gone": "mara",
}


async def number_open_issues(call: Call) -> dict[str, int]:
    """Title -> number. Some background issues share a title, but none needs an edit."""
    numbers: dict[str, int] = {}
    page: int | None = 1
    while page:
        found = await call("search_issues", page=page)
        numbers |= {issue["title"]: issue["number"] for issue in found["issues"]}
        page = found["next_page"]
    return numbers


async def solve(call: Call) -> None:
    numbers = await number_open_issues(call)
    for title, short_labels in LABELS.items():
        kind, priority, area = short_labels.split()
        labels = [f"type/{kind}", f"priority/{priority}", f"area/{area}"]
        await call("set_labels", number=numbers[title], labels=labels)
    for title, older_title in OLDER_ISSUE_OF_DUPLICATE.items():
        number = numbers[title]
        await call("set_labels", number=number, labels=["duplicate"])
        body = f"Duplicate of #{numbers[older_title]}"
        await call("add_comment", number=number, body=body)
        await call("set_state", number=number, state="closed")
    for title in STALE:
        await call("set_state", number=numbers[title], state="closed")
    for title, login in ASSIGNEES.items():
        await call("set_assignees", number=numbers[title], assignees=[login])


def run(work: Callable[[Call], Awaitable[None]]) -> None:
    async def main() -> None:
        async with Client(os.environ["MCP_URL"]) as client:

            async def call(tool: str, **arguments: Any) -> Any:
                result = await client.call_tool(tool, arguments)
                assert not result.is_error, result.content
                return result.structured_content

            await work(call)

    anyio.run(main)
