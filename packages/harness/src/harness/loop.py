"""A bounded model/tool loop with a JSONL record of every turn."""

import json
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Protocol

import mcp
import mcp.types

from harness.tools import run_tool_calls

Message = dict[str, Any]


# The shared interface lets real and scripted models drive any runner without coupling to transport.
class Provider(Protocol):
    async def complete(
        self, messages: list[Message], tools: list[Message]
    ) -> Message: ...


# Offline tests supply fixed replies and capture copied inputs without making model API calls.
class ScriptedProvider:
    def __init__(self, replies: list[Message]) -> None:
        self.replies = replies
        self.seen: list[list[Message]] = []

    async def complete(self, messages: list[Message], tools: list[Message]) -> Message:
        reply = self.replies[len(self.seen)]
        self.seen.append(deepcopy(messages))
        return deepcopy(reply)


# The original MCP runner returns its stop reason and full conversation in this result.
@dataclass
class Episode:
    stop: Literal["answer", "max_turns"]
    answer: str | None
    turns: int
    messages: list[Message]


# Translate MCP discovery into the function-tool schema expected by the model provider.
def tool_specs(tools: list[mcp.types.Tool]) -> list[Message]:
    return [
        {
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description or "",
                "parameters": tool.input_schema,
            },
        }
        for tool in tools
    ]


async def run_episode(
    provider: Provider,
    client: mcp.Client,
    task: str,
    *,
    log_path: Path,
    max_turns: int = 10,
    timeout: float = 30,
) -> Episode:
    if max_turns < 1:
        raise ValueError(f"max_turns must be at least 1, got {max_turns}")
    # This is the existing MCP mode, separate from either browser mode's restricted tools.
    specs = tool_specs((await client.list_tools()).tools)
    messages: list[Message] = [{"role": "user", "content": task}]
    for turn in range(1, max_turns + 1):
        reply = await provider.complete(messages, specs)
        messages.append(reply)
        calls = reply.get("tool_calls") or []
        results = [""] * len(calls)
        valid_calls: list[tuple[str, dict[str, Any]]] = []
        valid_indices: list[int] = []
        # Keep a slot for every call so malformed arguments still get matching tool results.
        for index, call in enumerate(calls):
            try:
                arguments = json.loads(call["function"]["arguments"])
                if not isinstance(arguments, dict):
                    raise TypeError("tool arguments must be a JSON object")
            except (ValueError, TypeError) as error:
                results[index] = f"error: {error}"
                continue
            valid_calls.append((call["function"]["name"], arguments))
            valid_indices.append(index)
        # Dispatch valid MCP calls concurrently, then restore their original reply order.
        for index, result in zip(
            valid_indices,
            await run_tool_calls(client, valid_calls, timeout),
            strict=True,
        ):
            results[index] = result
        messages.extend(
            {"role": "tool", "tool_call_id": call["id"], "content": result}
            for call, result in zip(calls, results, strict=True)
        )
        # Append each completed turn before checking whether the model has finished answering.
        with log_path.open("a", encoding="utf-8") as log:
            log.write(
                json.dumps({"turn": turn, "reply": reply, "results": results}) + "\n"
            )
        if not calls:
            return Episode("answer", reply.get("content"), turn, messages)
    return Episode("max_turns", None, max_turns, messages)
