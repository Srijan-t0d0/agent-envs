"""Seven MCP tools over Chatter's own Web API, acting as one user.

Every tool is one Web API call (plus users.list and auth.test to show names). Chatter's
permission, scope and validation checks run exactly as for the web UI, and an
{"ok": false, "error": ...} reply is returned to the model as a normal result.
This module never touches the database; the credential, if any, stays here.

Run: python -m chatter.mcp_server --api URL --port PORT
CHATTER_MCP_TOKEN supplies a bearer token. Leave it unset when the API origin
injects the acting user's credential itself (the rollout app does).
"""

import argparse
import os
from collections.abc import Awaitable, Callable
from typing import Any

import httpx
from mcp.server.mcpserver import MCPServer

Call = Callable[[str, dict[str, Any]], Awaitable[dict[str, Any]]]


def http_caller(client: httpx.AsyncClient) -> Call:
    """POST a Web API method as JSON; the client carries base URL and credential."""

    async def call(method: str, args: dict[str, Any]) -> dict[str, Any]:
        response = await client.post(f"/api/{method}", json=args)
        response.raise_for_status()
        reply: dict[str, Any] = response.json()
        return reply

    return call


def build_server(call: Call) -> MCPServer:
    server = MCPServer("Chatter")
    names: dict[str, str] = {}

    async def user_names() -> dict[str, str]:
        if not names:
            reply = await call("users.list", {})
            for user in reply.get("members", []) if reply.get("ok") else []:
                names[user["id"]] = user.get("real_name") or user["name"]
        return names

    me: dict[str, str] = {}

    async def self_id() -> str | None:
        if "id" not in me:
            reply = await call("auth.test", {})
            me["id"] = str(reply.get("user_id") or "") if reply.get("ok") else ""
        return me["id"] if me["id"] != "" else None

    async def with_names(reply: dict[str, Any], key: str) -> dict[str, Any]:
        """Label each message's author so people can be found by name."""
        if reply.get("ok") and isinstance(reply.get(key), list):
            known = await user_names()
            for message in reply[key]:
                if isinstance(message, dict) and message.get("user") in known:
                    message["user_name"] = known[message["user"]]
        return reply

    @server.tool()
    async def list_channels() -> dict[str, Any]:
        """List channels and direct messages with their ids, whether you are a member and whether they are archived. A direct message is named after the other people in it."""
        reply = await call(
            "conversations.list",
            {"types": "public_channel,private_channel,im,mpim", "limit": 200},
        )
        if reply.get("ok"):
            known = await user_names()
            channels = []
            for channel in reply.get("channels", []):
                item = {
                    key: channel.get(key)
                    for key in ("id", "name", "is_private", "is_archived", "is_member")
                }
                if channel.get("is_im"):
                    # Chatter names the other person; a self-DM names you.
                    item["name"] = known.get(channel["user"], channel["user"])
                    item["is_direct_message"] = True
                elif channel.get("is_mpim"):
                    me = await self_id()
                    item["name"] = ", ".join(
                        known.get(uid, uid)
                        for uid in channel.get("members") or []
                        if uid != me
                    )
                    item["is_direct_message"] = True
                channels.append(item)
            reply["channels"] = channels
        return reply

    @server.tool()
    async def join_channel(channel: str) -> dict[str, Any]:
        """Join a public channel. channel is a channel id."""
        return await call("conversations.join", {"channel": channel})

    @server.tool()
    async def read_channel(channel: str, limit: int = 50) -> dict[str, Any]:
        """Read a channel's recent top-level messages, newest first. channel is a channel id."""
        return await with_names(
            await call("conversations.history", {"channel": channel, "limit": limit}),
            "messages",
        )

    @server.tool()
    async def read_thread(channel: str, ts: str) -> dict[str, Any]:
        """Read a thread: the parent message (ts) and its replies. channel is a channel id."""
        return await with_names(
            await call("conversations.replies", {"channel": channel, "ts": ts}),
            "messages",
        )

    @server.tool()
    async def search_messages(query: str) -> dict[str, Any]:
        """Search messages you can see by text."""
        reply = await call("search.all", {"query": query})
        if reply.get("ok"):
            await with_names(reply.get("messages") or {}, "matches")
        return reply

    @server.tool()
    async def post_message(
        channel: str, text: str, thread_ts: str | None = None
    ) -> dict[str, Any]:
        """Post a message as yourself. channel is a channel id; pass thread_ts to reply in that thread."""
        args: dict[str, Any] = {"channel": channel, "text": text}
        if thread_ts is not None:
            args["thread_ts"] = thread_ts
        return await call("chat.postMessage", args)

    @server.tool()
    async def add_reaction(channel: str, timestamp: str, name: str) -> dict[str, Any]:
        """Add an emoji reaction (name without colons, e.g. eyes) to the message at timestamp."""
        return await call(
            "reactions.add", {"channel": channel, "timestamp": timestamp, "name": name}
        )

    return server


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--api", required=True, help="Chatter origin, e.g. http://127.0.0.1:PORT"
    )
    parser.add_argument("--host", default="127.0.0.1", help="address to listen on")
    parser.add_argument("--port", type=int, required=True, help="MCP port")
    parser.add_argument("--owner", help="attempt ownership marker for process tracking")
    args = parser.parse_args()
    token = os.environ.pop("CHATTER_MCP_TOKEN", None)
    client = httpx.AsyncClient(
        base_url=args.api,
        headers={"Authorization": f"Bearer {token}"} if token else {},
        trust_env=False,
        timeout=10,
    )
    build_server(http_caller(client)).run(
        transport="streamable-http", host=args.host, port=args.port
    )


if __name__ == "__main__":
    main()
