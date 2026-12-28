"""The one interface every agent loop uses to ask a model, and a scripted stand-in."""

from copy import deepcopy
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

    async def complete(self, messages: list[Message], tools: list[Message]) -> Message:
        reply = self.replies[len(self.seen)]
        self.seen.append(deepcopy(messages))
        return deepcopy(reply)
