import asyncio
import json
from typing import Any

import httpx
import pytest

from harness.openrouter import RETRYABLE, OpenRouterProvider, ProviderError

MESSAGE: dict[str, Any] = {
    "role": "assistant",
    "content": None,
    "tool_calls": [],
    "extra": "kept",
}
SUCCESS = {
    "choices": [{"message": MESSAGE}],
    "provider": "test-provider",
    "usage": {"prompt_tokens": 12, "cost": 0.01},
}


@pytest.mark.parametrize("routing", [None, {}, {"sort": "price"}])
def test_success(routing: dict[str, Any] | None) -> None:
    requests: list[httpx.Request] = []
    sleeps: list[float] = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=SUCCESS)

    async def sleep(delay: float) -> None:
        sleeps.append(delay)

    async def main() -> None:
        async with httpx.AsyncClient(
            base_url="https://openrouter.ai/api/v1",
            transport=httpx.MockTransport(handle),
        ) as http:
            provider = OpenRouterProvider(http, "model", routing=routing, sleep=sleep)
            messages = [{"role": "user", "content": "hi"}]
            tools = [{"type": "function", "function": {"name": "echo"}}]
            for _ in range(2):
                assert await provider.complete(messages, tools) == MESSAGE
            assert (
                provider.calls
                == [{"provider": "test-provider", "usage": SUCCESS["usage"]}] * 2
            )
            expected: dict[str, Any] = {
                "model": "model",
                "messages": messages,
                "tools": tools,
            }
            if routing is not None:
                expected["provider"] = routing
            assert all(json.loads(request.content) == expected for request in requests)

    asyncio.run(main())
    assert len(requests) == 2
    assert requests[0].method == "POST"
    assert str(requests[0].url) == "https://openrouter.ai/api/v1/chat/completions"
    assert sleeps == []


@pytest.mark.parametrize("status", [200, 429])
def test_retry_after(status: int) -> None:
    requests: list[httpx.Request] = []
    sleeps: list[float] = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if len(requests) == 1:
            return httpx.Response(
                status, json={"error": {"code": 429}}, headers={"Retry-After": "2.5"}
            )
        return httpx.Response(200, json=SUCCESS)

    async def sleep(delay: float) -> None:
        sleeps.append(delay)

    async def main() -> None:
        async with httpx.AsyncClient(
            base_url="https://example.test", transport=httpx.MockTransport(handle)
        ) as http:
            provider = OpenRouterProvider(http, "model", sleep=sleep)
            assert await provider.complete([], []) == MESSAGE
            assert len(provider.calls) == 1

    asyncio.run(main())
    assert len(requests) == 2
    assert sleeps == [2.5]


@pytest.mark.parametrize("status", [200, 401])
@pytest.mark.parametrize("html", [False, True])
def test_non_retryable(status: int, html: bool) -> None:
    requests: list[httpx.Request] = []
    sleeps: list[float] = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if html:
            return httpx.Response(status, text="<html>error</html>")
        return httpx.Response(
            status, json={"error": {"code": 401, "message": "User not found."}}
        )

    async def sleep(delay: float) -> None:
        sleeps.append(delay)

    async def main() -> None:
        async with httpx.AsyncClient(
            base_url="https://example.test", transport=httpx.MockTransport(handle)
        ) as http:
            provider = OpenRouterProvider(http, "model", sleep=sleep)
            match = f"{status}: <html>error" if html else "401: User not found."
            with pytest.raises(ProviderError, match=match):
                await provider.complete([], [])
            assert provider.calls == []

    asyncio.run(main())
    assert len(requests) == 1
    assert sleeps == []


@pytest.mark.parametrize("code", sorted(RETRYABLE) + ["transport"])
@pytest.mark.parametrize("attempts", [1, 3])
def test_giving_up(code: int | str, attempts: int) -> None:
    requests: list[httpx.Request] = []
    sleeps: list[float] = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if code == "transport":
            raise httpx.ConnectError("offline", request=request)
        return httpx.Response(int(code), text="<html>unavailable</html>")

    async def sleep(delay: float) -> None:
        sleeps.append(delay)

    async def main() -> None:
        async with httpx.AsyncClient(
            base_url="https://example.test", transport=httpx.MockTransport(handle)
        ) as http:
            provider = OpenRouterProvider(
                http, "model", attempts=attempts, backoff=0.5, sleep=sleep
            )
            last = "ConnectError: offline" if code == "transport" else f"{code}: <html>"
            with pytest.raises(ProviderError, match=f"gave up.*last: {last}"):
                await provider.complete([], [])
            assert provider.calls == []

    asyncio.run(main())
    assert len(requests) == attempts
    assert sleeps == [0.5 * 2**i for i in range(attempts - 1)]
