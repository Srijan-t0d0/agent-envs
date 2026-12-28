"""OpenRouter chat completions with bounded retries."""

import asyncio
import math
from collections.abc import Awaitable, Callable
from typing import Any

import httpx

from harness.provider import Message

# Retry transient transport/server/rate-limit failures, not ordinary request errors.
RETRYABLE = {408, 429, 500, 502, 503, 504}


class ProviderError(Exception):
    pass


class TransientError(ProviderError):
    """A failure that the same request may survive on a later try."""

    def __init__(self, problem: str, retry_after: float | None = None) -> None:
        super().__init__(problem)
        self.retry_after = retry_after


def retry_after(response: httpx.Response) -> float | None:
    """The server's delay in seconds; None if absent, a date or not a usable number."""
    try:
        seconds = float(response.headers["Retry-After"])
    except (KeyError, ValueError):
        return None
    return seconds if math.isfinite(seconds) and seconds >= 0 else None


# All agent modes reuse this adapter; it requests model decisions, not browser actions.
class OpenRouterProvider:
    name = "OpenRouter"
    default_provider: str | None = None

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
        # Inject the HTTP client and sleep function so credentials and retries are testable.
        if attempts < 1:
            raise ValueError("attempts must be at least 1")
        self.http = http
        self.model = model
        self.attempts = attempts
        self.backoff = backoff
        self.routing = routing
        self.sleep = sleep
        self.calls: list[dict[str, Any]] = []

    def request_options(self) -> dict[str, Any]:
        return {}

    async def complete(self, messages: list[Message], tools: list[Message]) -> Message:
        # Forward messages/images and tool schemas unchanged through Chat Completions.
        body: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "tools": tools,
            **self.request_options(),
        }
        if self.routing is not None:
            body["provider"] = self.routing
        problem = "no response"
        # These retries repeat only the model request, never an executed browser block.
        for attempt in range(1, self.attempts + 1):
            delay = self.backoff * 2 ** (attempt - 1)
            try:
                return await self._request(body)
            except TransientError as error:
                problem = str(error)
                # Respect server pacing when supplied; otherwise use exponential backoff.
                if error.retry_after is not None:
                    delay = error.retry_after
            if attempt < self.attempts:
                await self.sleep(delay)
        raise ProviderError(
            f"{self.name} gave up after {self.attempts} attempts; last: {problem}"
        )

    async def _request(self, body: dict[str, Any]) -> Message:
        """One model request: its message, or TransientError if a retry may help."""
        try:
            response = await self.http.post("/chat/completions", json=body)
        except httpx.TransportError as error:
            raise TransientError(f"{type(error).__name__}: {error}") from error
        try:
            data = response.json()
        except ValueError:
            data = None
        # Normalize HTTP-level and JSON-embedded API errors into one retry decision.
        code = response.status_code
        detail = response.text[:200]
        if isinstance(data, dict) and "error" in data:
            api_error = data["error"]
            if isinstance(api_error, dict):
                error_code = api_error.get("code")
                if type(error_code) is int:
                    code = error_code
                detail = api_error.get("message", detail)
        elif response.is_success and isinstance(data, dict):
            return self._accept(data)
        problem = f"{code}: {detail}"
        if code not in RETRYABLE:
            raise ProviderError(f"{self.name} error {problem}")
        raise TransientError(problem, retry_after(response))

    def _accept(self, data: dict[str, Any]) -> Message:
        try:
            message: Message = data["choices"][0]["message"]
        except (KeyError, IndexError, TypeError) as error:
            raise ProviderError(f"{self.name} reply has no message") from error
        # Keep real provider/usage metadata for the runner's evidence and totals.
        self.calls.append(
            {
                "provider": data.get("provider", self.default_provider),
                "usage": data.get("usage", {}),
            }
        )
        return message
