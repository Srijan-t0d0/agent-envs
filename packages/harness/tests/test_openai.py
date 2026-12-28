import asyncio
import json

import httpx
import pytest

from harness.openai import OpenAIProvider
from harness.openrouter import ProviderError


def test_direct_openai_request_and_usage() -> None:
    requests: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"role": "assistant", "content": "ok"}}],
                "usage": {"prompt_tokens": 7},
            },
        )

    async def run() -> None:
        async with httpx.AsyncClient(
            base_url="https://api.openai.com/v1", transport=httpx.MockTransport(handle)
        ) as http:
            provider = OpenAIProvider(http, "gpt-6-luna")
            assert (
                await provider.complete([{"role": "user", "content": "hello"}], [])
            )["content"] == "ok"
            (call,) = provider.calls
            assert (call["provider"], call["usage"]) == ("OpenAI", {"prompt_tokens": 7})
            provider.routing = {"only": ["x"]}
            with pytest.raises(ValueError, match="routing"):
                await provider.complete([], [])

    asyncio.run(run())
    assert len(requests) == 1
    assert str(requests[0].url) == "https://api.openai.com/v1/chat/completions"
    assert json.loads(requests[0].content) == {
        "model": "gpt-6-luna",
        "messages": [{"role": "user", "content": "hello"}],
        "tools": [],
        "reasoning_effort": "none",
        "max_completion_tokens": 4096,
    }


def test_openai_errors_use_http_status_and_provider_name() -> None:
    requests: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            429, json={"error": {"code": "rate_limit_exceeded", "message": "slow down"}}
        )

    async def run() -> None:
        async with httpx.AsyncClient(
            base_url="https://api.openai.com/v1", transport=httpx.MockTransport(handle)
        ) as http:
            provider = OpenAIProvider(http, "gpt-6-luna", attempts=2, backoff=0)
            with pytest.raises(ProviderError, match="OpenAI gave up.*429: slow down"):
                await provider.complete([], [])
            assert provider.calls == []

    asyncio.run(run())
    assert len(requests) == 2
