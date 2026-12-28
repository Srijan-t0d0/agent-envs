"""OpenRouter chat completions with bounded retries."""

import asyncio
import math
import time
from collections.abc import Awaitable, Callable
from typing import Any

import httpx

from harness.evidence import sanitize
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


def saved_error(error: BaseException) -> str:
    """An error as text that may be saved: a server can repeat the key it was sent."""
    return str(sanitize(f"{type(error).__name__}: {error}"))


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
        self.calls: list[dict[str, Any]] = []  # one per reply that was returned
        self.failed_calls: list[dict[str, Any]] = []  # gave up, refused or cancelled

    def request_options(self) -> dict[str, Any]:
        return {}

    def extra_facts(self, data: dict[str, Any]) -> dict[str, Any]:
        """What else to keep from a reply; raise ProviderError if it is missing."""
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
        tries: list[dict[str, Any]] = []
        try:
            message, facts = self._accept(await self._request_with_retries(body, tries))
        except BaseException as error:
            self.failed_calls.append({"error": saved_error(error), "tries": tries})
            raise
        self.calls.append({**facts, "tries": tries})
        return message

    async def _request_with_retries(
        self, body: dict[str, Any], tries: list[dict[str, Any]]
    ) -> dict[str, Any]:
        """The first successful response. Every try is added to tries as it ends."""
        problem = "no response"
        # These retries repeat only the model request, never an executed browser block.
        for attempt in range(1, self.attempts + 1):
            delay = self.backoff * 2 ** (attempt - 1)
            try:
                return await self._timed_request(body, tries)
            except TransientError as error:
                problem = str(error)
                # Respect server pacing when supplied; otherwise use exponential backoff.
                if error.retry_after is not None:
                    delay = error.retry_after
            if attempt < self.attempts:
                tries[-1]["wait_seconds"] = delay
                await self.sleep(delay)
        raise ProviderError(
            f"{self.name} gave up after {self.attempts} attempts; last: {problem}"
        )

    async def _timed_request(
        self, body: dict[str, Any], tries: list[dict[str, Any]]
    ) -> dict[str, Any]:
        start = time.monotonic()
        problem = None
        try:
            return await self._request(body)
        except BaseException as error:
            problem = saved_error(error)
            raise
        finally:
            seconds = time.monotonic() - start
            tries.append({"seconds": seconds, "error": problem, "wait_seconds": None})

    async def _request(self, body: dict[str, Any]) -> dict[str, Any]:
        """One model request: its response, or TransientError if a retry may help."""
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
            return data
        problem = f"{code}: {detail}"
        if code not in RETRYABLE:
            raise ProviderError(f"{self.name} error {problem}")
        raise TransientError(problem, retry_after(response))

    def _accept(self, data: dict[str, Any]) -> tuple[Message, dict[str, Any]]:
        """The model's message, and the facts to keep about the call."""
        try:
            choice = data["choices"][0]
            message: Message = choice["message"]
        except (KeyError, IndexError, TypeError) as error:
            raise ProviderError(f"{self.name} reply has no message") from error
        return message, {
            "provider": data.get("provider", self.default_provider),
            "usage": data.get("usage", {}),
            "request_id": data.get("id"),
            "model": data.get("model"),  # the one that answered, not the one asked for
            "finish_reason": choice.get("finish_reason"),
            **self.extra_facts(data),
        }
