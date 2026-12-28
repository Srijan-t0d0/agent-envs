"""The MCP tools act through Chatter's Web API with the same checks as HTTP."""

import ast
import asyncio
import json
from pathlib import Path
from typing import Any

from chatter_client import json_reply
from fastapi.testclient import TestClient
from mcp import Client
from mcp.types import TextContent
from sqlalchemy import MetaData, create_engine, select

import chatter.mcp_server
from chatter.mcp_server import Call, build_server

ANA = {"Authorization": "Bearer xoxp-ana"}


def caller(client: TestClient) -> Call:
    async def call(method: str, args: dict[str, Any]) -> dict[str, Any]:
        return json_reply(client.post(f"/api/{method}", json=args, headers=ANA))

    return call


def tool(client: TestClient, tool_name: str, /, **arguments: Any) -> dict[str, Any]:
    async def run() -> dict[str, Any]:
        async with Client(build_server(caller(client))) as mcp:
            result = await mcp.call_tool(tool_name, arguments)
            assert not result.is_error
            content = result.content[0]
            assert isinstance(content, TextContent)
            reply: dict[str, Any] = json.loads(content.text)
            return reply

    return asyncio.run(run())


def rows(url: str) -> dict[str, list[str]]:
    """Every row of every table, so any extra write shows up."""
    engine = create_engine(url)
    try:
        with engine.connect() as conn:
            metadata = MetaData()
            metadata.reflect(bind=conn)
            return {
                name: sorted(repr(tuple(row)) for row in conn.execute(select(table)))
                for name, table in metadata.tables.items()
            }
    finally:
        engine.dispose()


def test_post_to_general_as_ana(client: TestClient) -> None:
    reply = tool(client, "post_message", channel="C0000GEN", text="hello from mcp")
    assert reply["ok"] is True
    assert reply["message"]["user"] == "U0000ANA"
    history = client.get("/api/conversations.history?channel=C0000GEN", headers=ANA)
    assert history.json()["messages"][0]["text"] == "hello from mcp"


def test_not_in_channel_is_a_readable_result(client: TestClient) -> None:
    reply = tool(client, "post_message", channel="C0000RND", text="hi")
    assert reply == {"ok": False, "error": "not_in_channel"}


def test_archived_channel_is_a_readable_result(client: TestClient) -> None:
    reply = tool(client, "post_message", channel="C0000OLD", text="hi")
    assert reply["ok"] is False and reply["error"] == "is_archived"


def test_read_tools_name_authors(client: TestClient) -> None:
    channels = tool(client, "list_channels")["channels"]
    assert {
        "id": "C0000RND",
        "name": "random",
        "is_private": False,
        "is_archived": False,
        "is_member": False,
    } in channels
    history = tool(client, "read_channel", channel="C0000ENG")["messages"]
    assert {m["user_name"] for m in history} >= {"Ben Okafor", "Ops Bot"}
    thread = tool(client, "read_thread", channel="C0000GEN", ts="1793444400.000200")
    assert [m["text"] for m in thread["messages"]][1:] == [
        "Works for me.",
        "I'll update the calendar invite.",
    ]
    found = tool(client, "search_messages", query="checkout")
    assert found["ok"] is True


def test_join_channel_then_reply(world_url: str, client: TestClient) -> None:
    """Joining #random through MCP equals the web UI's conversations.join."""
    from chatter.api import create_app
    from chatter.world import drop_world, fresh_world

    joined = tool(client, "join_channel", channel="C0000RND")
    assert joined["ok"] is True and joined["channel"]["is_member"] is True
    reply = tool(
        client,
        "post_message",
        channel="C0000RND",
        text="Count me in too.",
        thread_ts="1793439000.000100",
    )
    assert reply["ok"] is True
    other = fresh_world(prune_templates=False)
    try:
        with TestClient(create_app(other)) as http:
            http.post(
                "/api/conversations.join", headers=ANA, json={"channel": "C0000RND"}
            )
            http.post(
                "/api/chat.postMessage",
                headers=ANA,
                json={
                    "channel": "C0000RND",
                    "text": "Count me in too.",
                    "thread_ts": "1793439000.000100",
                },
            )
        assert rows(world_url) == rows(other)
    finally:
        drop_world(other)


def test_join_archived_channel_is_a_readable_result(
    world_url: str, client: TestClient
) -> None:
    before = rows(world_url)
    reply = tool(client, "join_channel", channel="C0000OLD")
    assert reply == {"ok": False, "error": "is_archived"}
    assert rows(world_url) == before


def test_list_channels_names_direct_messages(client: TestClient) -> None:
    channels = {c["id"]: c for c in tool(client, "list_channels")["channels"]}
    assert channels["D0ANACHO"] == {
        "id": "D0ANACHO",
        "name": "Cho Min-jun",
        "is_private": True,
        "is_archived": False,
        "is_member": True,
        "is_direct_message": True,
    }
    assert channels["G0ACHDIA"]["name"] == "Cho Min-jun, Dia Kapoor"
    assert channels["D000ANA0"]["name"] == "Ana Silva"
    # Other people's DMs stay invisible, and channels are listed as before.
    assert "D000BEN0" not in channels
    assert channels["C0000ENG"] == {
        "id": "C0000ENG",
        "name": "engineering",
        "is_private": False,
        "is_archived": False,
        "is_member": True,
    }


def test_tool_matches_http_effect(world_url: str, client: TestClient) -> None:
    """A reply and a reaction through MCP equal the same two calls over HTTP."""
    from chatter.api import create_app
    from chatter.world import drop_world, fresh_world

    tool(
        client,
        "post_message",
        channel="C0000GEN",
        text="same",
        thread_ts="1793444400.000200",
    )
    tool(
        client,
        "add_reaction",
        channel="C0000ENG",
        timestamp="1793445000.000200",
        name="eyes",
    )
    other = fresh_world(prune_templates=False)
    try:
        with TestClient(create_app(other)) as http:
            http.post(
                "/api/chat.postMessage",
                headers=ANA,
                json={
                    "channel": "C0000GEN",
                    "text": "same",
                    "thread_ts": "1793444400.000200",
                },
            )
            http.post(
                "/api/reactions.add",
                headers=ANA,
                json={
                    "channel": "C0000ENG",
                    "timestamp": "1793445000.000200",
                    "name": "eyes",
                },
            )
        assert rows(world_url) == rows(other)
    finally:
        drop_world(other)


def test_no_database_imports() -> None:
    source = Path(chatter.mcp_server.__file__).read_text()
    imported = {
        alias.name if isinstance(node, ast.Import) else node.module or ""
        for node in ast.walk(ast.parse(source))
        if isinstance(node, (ast.Import, ast.ImportFrom))
        for alias in node.names
    }
    banned = (
        "sqlalchemy",
        "sqlmodel",
        "chatter.models",
        "chatter.world",
        "chatter.conversations",
        "chatter.api",
        "psycopg",
    )
    assert not [name for name in imported if name.startswith(banned)]
