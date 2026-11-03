"""OpenRouter chat completions with bounded retries."""

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

import httpx

from harness.loop import Message

RETRYABLE = {408, 429, 500, 502, 503, 504}


class ProviderError(Exception):
    pass


class OpenRouterProvider:
    def __init__(
        self,
        http: httpx.AsyncClient,
        model: str,
        *,
        attempts: int = 3,
        backoff: float = 1.0,
        routing: dict[str, Any] | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        if attempts < 1:
            raise ValueError("attempts must be at least 1")
        self.http = http
        self.model = model
        self.attempts = attempts
        self.backoff = backoff
        self.routing = routing
        self.sleep = sleep
        self.calls: list[dict[str, Any]] = []

    async def complete(self, messages: list[Message], tools: list[Message]) -> Message:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "tools": tools,
        }
        if self.routing is not None:
            body["provider"] = self.routing
        problem = "no response"
        for attempt in range(1, self.attempts + 1):
            delay = self.backoff * 2 ** (attempt - 1)
            try:
                response = await self.http.post("/chat/completions", json=body)
            except httpx.TransportError as error:
                problem = f"{type(error).__name__}: {error}"
            else:
                try:
                    data = response.json()
                except ValueError:
                    data = None
                code = response.status_code
                detail = response.text[:200]
                if isinstance(data, dict) and "error" in data:
                    code = data["error"]["code"]
                    detail = data["error"].get("message", detail)
                elif response.is_success and isinstance(data, dict):
                    message: Message = data["choices"][0]["message"]
                    self.calls.append(
                        {
                            "provider": data.get("provider"),
                            "usage": data.get("usage", {}),
                        }
                    )
                    return message
                problem = f"{code}: {detail}"
                if code not in RETRYABLE:
                    raise ProviderError(f"OpenRouter error {problem}")
                if "Retry-After" in response.headers:
                    delay = float(response.headers["Retry-After"])
            if attempt < self.attempts:
                await self.sleep(delay)
        raise ProviderError(
            f"OpenRouter gave up after {self.attempts} attempts; last: {problem}"
        )
