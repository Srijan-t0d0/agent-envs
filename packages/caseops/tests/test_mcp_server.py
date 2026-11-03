"""MCP tools: thin, truthful, safe when calls run at the same time."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path
from typing import Any

import anyio
import pytest
from mcp import Client
from mcp.server.mcpserver import MCPServer
from mcp_types import CallToolResult, TextContent

from caseops import domain
from caseops.db import connect, open_world
from caseops.mcp_server import build_server
from caseops.policy import POLICY_TEXT
from caseops.seed import seed_world


@pytest.fixture
def world_path(tmp_path: Path) -> str:
    path = str(tmp_path / "world.db")
    with closing(open_world(path)) as connection:
        seed_world(connection)
    return path


@pytest.fixture
def server(world_path: str) -> MCPServer:
    return build_server(world_path)


@pytest.fixture
def db(world_path: str) -> Iterator[sqlite3.Connection]:
    """A separate connection, to check what the tools really stored."""
    with closing(connect(world_path)) as connection:
        yield connection


def call_all(
    server: MCPServer, calls: list[tuple[str, dict[str, Any]]]
) -> list[CallToolResult]:
    """Send every call at once, the way a busy client could, and wait for all."""
    results: list[CallToolResult | None] = [None] * len(calls)

    async def send(index: int, name: str, arguments: dict[str, Any]) -> None:
        async with Client(server) as client:
            results[index] = await client.call_tool(name, arguments)

    async def main() -> None:
        async with anyio.create_task_group() as group:
            for index, (name, arguments) in enumerate(calls):
                group.start_soon(send, index, name, arguments)

    anyio.run(main)
    return [result for result in results if result is not None]


def call(server: MCPServer, name: str, **arguments: Any) -> CallToolResult:
    return call_all(server, [(name, arguments)])[0]


def text(result: CallToolResult) -> str:
    content = result.content[0]
    assert isinstance(content, TextContent)
    return content.text


def test_the_six_tools_are_listed(server: MCPServer) -> None:
    async def names() -> set[str]:
        async with Client(server) as client:
            return {tool.name for tool in (await client.list_tools()).tools}

    assert anyio.run(names) == {
        "search_tickets",
        "get_ticket",
        "get_policy",
        "update_ticket",
        "issue_refund",
        "merge_tickets",
    }


def test_search_returns_the_domain_result(
    server: MCPServer, db: sqlite3.Connection
) -> None:
    result = call(server, "search_tickets", customer_id=4, limit=2)
    assert not result.is_error
    assert result.structured_content == domain.search_tickets(
        db, customer_id=4, limit=2
    )


def test_get_ticket_includes_customer_order_and_audit(server: MCPServer) -> None:
    call(server, "issue_refund", ticket_id=1, amount_cents=1000)
    result = call(server, "get_ticket", ticket_id=1)
    assert not result.is_error
    ticket = result.structured_content
    assert ticket is not None
    assert ticket["body"] == "I was charged twice for order 101."
    assert ticket["customer"]["id"] == 3
    assert ticket["order"]["id"] == 101
    assert ticket["order"]["refunded_cents"] == 1000
    assert ticket["audit"] == [
        {
            "action": "refund",
            "before": {"refunded_cents": 0},
            "after": {"refunded_cents": 1000},
            "at": "2026-09-15T12:00:00Z",
        }
    ]


def test_ticket_without_order_has_order_none(server: MCPServer) -> None:
    ticket = call(server, "get_ticket", ticket_id=8).structured_content
    assert ticket is not None
    assert ticket["order"] is None
    assert ticket["audit"] == []


def test_get_policy_returns_the_policy_text(server: MCPServer) -> None:
    assert text(call(server, "get_policy")) == POLICY_TEXT


def test_update_is_stored(server: MCPServer, db: sqlite3.Connection) -> None:
    result = call(server, "update_ticket", ticket_id=7, priority="high")
    assert not result.is_error
    stored = db.execute("SELECT priority FROM tickets WHERE id = 7").fetchone()
    assert stored["priority"] == "high"


def test_merge_is_stored(server: MCPServer, db: sqlite3.Connection) -> None:
    result = call(server, "merge_tickets", duplicate_id=4, target_id=3)
    assert not result.is_error
    stored = db.execute("SELECT merged_into FROM tickets WHERE id = 4").fetchone()
    assert stored["merged_into"] == 3


@pytest.mark.parametrize(
    ("name", "arguments", "code", "hint"),
    [
        ("get_ticket", {"ticket_id": 999}, "not_found", "search_tickets"),
        (
            "issue_refund",
            {"ticket_id": 2, "amount_cents": 15_000},
            "over_limit",
            "escalat",
        ),
        ("update_ticket", {"ticket_id": 6, "status": "open"}, "ticket_locked", ""),
        ("search_tickets", {"cursor": "abc"}, "invalid_value", "next_cursor"),
        ("merge_tickets", {"duplicate_id": 5, "target_id": 3}, "cannot_merge", ""),
    ],
)
def test_domain_errors_reach_the_agent_with_code_and_hint(
    server: MCPServer,
    db: sqlite3.Connection,
    name: str,
    arguments: dict[str, Any],
    code: str,
    hint: str,
) -> None:
    before = list(db.iterdump())
    result = call(server, name, **arguments)
    assert result.is_error
    assert f"{code}: " in text(result)
    assert "Hint: " in text(result)
    assert hint in text(result).split("Hint: ")[1]
    assert list(db.iterdump()) == before


def test_values_outside_the_schema_are_rejected(
    server: MCPServer, db: sqlite3.Connection
) -> None:
    before = list(db.iterdump())
    result = call(server, "update_ticket", ticket_id=7, status="done")
    assert result.is_error
    assert list(db.iterdump()) == before


def test_status_choices_are_in_the_tool_schema(server: MCPServer) -> None:
    async def schema() -> dict[str, Any]:
        async with Client(server) as client:
            tools = (await client.list_tools()).tools
            return next(t for t in tools if t.name == "update_ticket").input_schema

    status = anyio.run(schema)["properties"]["status"]
    assert {"enum": ["open", "pending", "closed"], "type": "string"} in status["anyOf"]


def test_parallel_refunds_respect_the_limit(
    server: MCPServer, db: sqlite3.Connection
) -> None:
    # Ticket 2's order is $250. The per-ticket limit is $100: ten $10 refunds.
    results = call_all(
        server,
        [("issue_refund", {"ticket_id": 2, "amount_cents": 1000})] * 20,
    )
    succeeded = [result for result in results if not result.is_error]
    refused = [result for result in results if result.is_error]
    assert len(succeeded) == 10
    assert all("over_limit: " in text(result) for result in refused)
    rows = db.execute("SELECT COUNT(*), SUM(amount_cents) FROM refunds").fetchone()
    assert tuple(rows) == (10, 10_000)
