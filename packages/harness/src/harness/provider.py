"""The one interface every agent loop uses to ask a model, and a scripted stand-in."""

import json
from copy import deepcopy
from pathlib import Path
from typing import Any, Protocol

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
        self.calls: list[Message] = []  # no call was made, so there is nothing to bill
        self.failed_calls: list[Message] = []

    async def complete(self, messages: list[Message], tools: list[Message]) -> Message:
        reply = self.replies[len(self.seen)]
        self.seen.append(deepcopy(messages))
        return deepcopy(reply)


def load_script(path: Path) -> list[Message]:
    """Turn a reviewed JSON script into assistant replies for ScriptedProvider.

    An item is text, a tool call, or a list of tool calls that one reply makes.
    """
    replies: list[Message] = []
    for number, item in enumerate(json.loads(path.read_text())):
        if isinstance(item, dict) and set(item) == {"content"}:
            replies.append({"role": "assistant", "content": item["content"]})
            continue
        calls = item if isinstance(item, list) else [item]
        if not calls or any(set(call) != {"tool", "arguments"} for call in calls):
            raise ValueError(f"script item {number} must be tool calls or content")
        replies.append(
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": f"call_{number}" + (f"_{index}" if index else ""),
                        "type": "function",
                        "function": {
                            "name": call["tool"],
                            "arguments": json.dumps(call["arguments"]),
                        },
                    }
                    for index, call in enumerate(calls)
                ],
            }
        )
    return replies
