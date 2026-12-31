import asyncio
import json
from pathlib import Path
from typing import Any, override

import pytest
from mcp import Client
from mcp.server.mcpserver import MCPServer

from harness.provider import Message, ScriptedProvider
from harness.tools import run_tool_calls
from harness.tools_agent import run_episode, tool_specs


# Build synthetic assistant tool calls with stable IDs for matching result assertions.
def tool_reply(*arguments: str, name: str = "echo") -> Message:
    return {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {
                "id": f"call_{index}",
                "type": "function",
                "function": {"name": name, "arguments": value},
            }
            for index, value in enumerate(arguments)
        ],
    }


# Both tools must start before either returns, proving MCP concurrency and ordered results.
def test_parallel_calls_then_answer(tmp_path: Path) -> None:
    server = MCPServer("parallel world")
    started: list[str] = []
    both_started = asyncio.Event()

    @server.tool()
    async def echo(value: str) -> str:
        """Echo a value after both calls start."""
        started.append(value)
        if len(started) == 2:
            both_started.set()
        await both_started.wait()
        return value

    log_path = tmp_path / "episode.jsonl"
    reply = tool_reply('{"value": "first"}', '{"value": "second"}')
    answer = {"role": "assistant", "content": "done"}

    # Inspect discovered schemas and the first durable log before supplying the next reply.
    class CheckingProvider(ScriptedProvider):
        @override
        async def complete(
            self, messages: list[Message], tools: list[Message]
        ) -> Message:
            assert tools == [
                {
                    "type": "function",
                    "function": {
                        "name": "echo",
                        "description": "Echo a value after both calls start.",
                        "parameters": {
                            "properties": {
                                "value": {"title": "Value", "type": "string"}
                            },
                            "required": ["value"],
                            "title": "echoArguments",
                            "type": "object",
                        },
                    },
                }
            ]
            if self.seen:
                turn = json.loads(log_path.read_text())
                assert (turn["turn"], turn["reply"]) == (1, reply)
                assert turn["results"] == ["first", "second"]
            return await super().complete(messages, tools)

    provider = CheckingProvider([reply, answer])

    async def main() -> None:
        async with Client(server) as client:
            episode = await run_episode(
                provider, client, "echo twice", log_path=log_path, timeout=1
            )
        assert (episode.stop, episode.answer, episode.turns) == ("answer", "done", 2)
        assert provider.seen[0] == [{"role": "user", "content": "echo twice"}]
        assert provider.seen[1] == [
            *provider.seen[0],
            reply,
            {"role": "tool", "tool_call_id": "call_0", "content": "first"},
            {"role": "tool", "tool_call_id": "call_1", "content": "second"},
        ]
        assert episode.messages == [*provider.seen[1], answer]
        # Recorded provider inputs are copies, not aliases that later mutations can rewrite.
        episode.messages[1]["tool_calls"][0]["function"]["name"] = "changed"
        assert provider.seen[1][1]["tool_calls"][0]["function"]["name"] == "echo"

    asyncio.run(main())
    assert sorted(started) == ["first", "second"]
    logs = [json.loads(line) for line in log_path.read_text().splitlines()]
    assert [(turn["turn"], turn["reply"], turn["results"]) for turn in logs] == [
        (1, reply, ["first", "second"]),
        (2, answer, []),
    ]
    assert len(logs[0]["tool_seconds"]) == 2
    # The calls overlap, so together they take less than one after the other.
    assert max(logs[0]["tool_seconds"]) <= logs[0]["execution_seconds"]
    assert logs[0]["execution_seconds"] <= logs[0]["duration_seconds"]


# Invalid argument JSON gets an error in its original slot without blocking a valid sibling call.
@pytest.mark.parametrize("bad", ["{", "[]", '"text"', "null", "1"])
def test_bad_arguments_do_not_block_valid_calls(tmp_path: Path, bad: str) -> None:
    server = MCPServer("argument world")
    called: list[str] = []

    @server.tool()
    def echo(value: str) -> str:
        called.append(value)
        return value

    provider = ScriptedProvider(
        [
            tool_reply(bad, '{"value": "ok"}', bad),
            {"role": "assistant", "content": "done"},
        ]
    )

    async def main() -> None:
        async with Client(server) as client:
            episode = await run_episode(
                provider, client, "test", log_path=tmp_path / "log.jsonl"
            )
        results = episode.messages[2:5]
        assert [message["tool_call_id"] for message in results] == [
            "call_0",
            "call_1",
            "call_2",
        ]
        assert results[0]["content"].startswith("error:")
        assert results[1]["content"] == "ok"
        assert results[2]["content"].startswith("error:")

    asyncio.run(main())
    assert called == ["ok"]


# Repeated tool requests stop at the configured budget and append rather than overwrite logs.
def test_max_turns(tmp_path: Path) -> None:
    server = MCPServer("bounded world")

    @server.tool()
    def echo(value: str) -> str:
        return value

    provider = ScriptedProvider([tool_reply('{"value": "again"}')] * 3)
    log_path = tmp_path / "log.jsonl"
    log_path.write_text('{"previous": true}\n')

    async def main() -> None:
        async with Client(server) as client:
            episode = await run_episode(
                provider, client, "repeat", log_path=log_path, max_turns=3
            )
        assert (episode.stop, episode.answer, episode.turns) == ("max_turns", None, 3)
        assert len(provider.seen) == 3
        assert len(episode.messages) == 7

    asyncio.run(main())
    logs = [json.loads(line) for line in log_path.read_text().splitlines()]
    assert logs[0] == {"previous": True}
    assert [line["turn"] for line in logs[1:]] == [1, 2, 3]


# Exceptions, timeouts and unknown tools become results that let the model recover.
@pytest.mark.parametrize("name", ["fail", "slow", "missing"])
def test_tool_failures_are_results(tmp_path: Path, name: str) -> None:
    server = MCPServer("error world")

    @server.tool()
    def fail() -> str:
        raise RuntimeError("broken")

    @server.tool()
    async def slow() -> str:
        await asyncio.sleep(10)
        return "too late"

    provider = ScriptedProvider(
        [tool_reply("{}", name=name), {"role": "assistant", "content": "recovered"}]
    )

    async def main() -> None:
        async with Client(server) as client:
            episode = await run_episode(
                provider, client, "test", log_path=tmp_path / "log.jsonl", timeout=0.1
            )
        assert episode.answer == "recovered"
        assert episode.messages[2]["content"].startswith("error:")

    asyncio.run(main())


# A disconnected MCP session must yield an error result instead of crashing dispatch.
def test_disconnected_client_returns_error() -> None:
    async def main() -> None:
        client = Client(MCPServer("disconnected world"))
        results = await run_tool_calls(client, [("missing", {})], timeout=1)
        assert len(results) == 1
        assert results[0].text.startswith("error:")

    asyncio.run(main())


# Missing optional descriptions still produce a valid function-tool schema.
def test_tool_specs_without_description() -> None:
    import mcp.types

    schema: dict[str, Any] = {"type": "object", "properties": {}}
    tool = mcp.types.Tool.model_validate({"name": "empty", "inputSchema": schema})
    assert tool_specs([tool]) == [
        {
            "type": "function",
            "function": {"name": "empty", "description": "", "parameters": schema},
        }
    ]
