"""Direct OpenAI Chat Completions using a host-owned HTTP client."""

from typing import override

from harness.openrouter import OpenRouterProvider
from harness.provider import Message


class OpenAIProvider(OpenRouterProvider):
    name = "OpenAI"
    default_provider = "OpenAI"

    @override
    def request_options(self) -> dict[str, str | int]:
        # GPT-6 Luna Chat Completions supports function calling only without reasoning.
        if self.model == "gpt-6-luna":
            return {"reasoning_effort": "none", "max_completion_tokens": 4096}
        return {}

    @override
    async def complete(self, messages: list[Message], tools: list[Message]) -> Message:
        if self.routing is not None:
            raise ValueError("OpenAI does not support OpenRouter routing")
        return await super().complete(messages, tools)
