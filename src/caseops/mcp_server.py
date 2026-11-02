"""MCP tools over the CaseOps domain. Each call uses its own connection."""

import sqlite3
import sys
from collections.abc import Generator
from contextlib import closing, contextmanager
from typing import Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from caseops import domain
from caseops.db import connect
from caseops.errors import DomainError
from caseops.policy import POLICY_TEXT


def build_server(world_path: str) -> MCPServer:
    """Build the six tools for an existing CaseOps world."""
    server = MCPServer("CaseOps")

    @contextmanager
    def connection() -> Generator[sqlite3.Connection]:
        with closing(connect(world_path)) as db:
            try:
                yield db
            except DomainError as error:
                raise ToolError(f"{error.code}: {error}. Hint: {error.hint}") from error

    @server.tool()
    def search_tickets(
        text: str | None = None,
        status: Literal["open", "pending", "closed", "merged"] | None = None,
        customer_id: int | None = None,
        limit: int = 20,
        cursor: str | None = None,
    ) -> dict[str, object]:
        """Find tickets by text, status or customer; pass next_cursor to get the next page."""
        with connection() as db:
            return domain.search_tickets(
                db,
                text=text,
                status=status,
                customer_id=customer_id,
                limit=limit,
                cursor=cursor,
            )

    @server.tool()
    def get_ticket(ticket_id: int) -> dict[str, object]:
        """Read a ticket's full body, customer, order, refund total and audit history."""
        with connection() as db:
            return domain.get_ticket(db, ticket_id)

    @server.tool()
    def get_policy() -> str:
        """Read the support policy before deciding how to handle a ticket."""
        with connection():
            return POLICY_TEXT

    @server.tool()
    def update_ticket(
        ticket_id: int,
        status: Literal["open", "pending", "closed"] | None = None,
        priority: Literal["low", "normal", "high", "urgent"] | None = None,
        category: Literal["billing", "shipping", "technical", "account", "escalation"]
        | None = None,
    ) -> dict[str, object]:
        """Change an editable ticket's status, priority or category and record the change."""
        with connection() as db:
            return domain.update_ticket(
                db, ticket_id, status=status, priority=priority, category=category
            )

    @server.tool()
    def issue_refund(ticket_id: int, amount_cents: int) -> dict[str, int]:
        """Refund the ticket's order by a whole number of cents within policy limits."""
        with connection() as db:
            return domain.issue_refund(db, ticket_id, amount_cents)

    @server.tool()
    def merge_tickets(duplicate_id: int, target_id: int) -> dict[str, object]:
        """Merge a duplicate into a target ticket for the same customer."""
        with connection() as db:
            return domain.merge_tickets(db, duplicate_id, target_id)

    return server


if __name__ == "__main__":
    build_server(sys.argv[1]).run(transport="streamable-http", host="0.0.0.0")
