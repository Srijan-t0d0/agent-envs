import asyncio
import base64
import json
import struct
import zlib
from typing import Any

import httpx
import pytest

from harness.evidence import sanitize
from harness.openrouter import RETRYABLE, OpenRouterProvider, ProviderError

# Shared synthetic completion preserves extra fields and provider usage metadata.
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
    # Mock HTTP to check request routing and call accounting without network access.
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
            assert [(call["provider"], call["usage"]) for call in provider.calls] == [
                ("test-provider", SUCCESS["usage"])
            ] * 2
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


def test_multimodal_request_is_independent_of_sanitized_log() -> None:
    # Sanitizing evidence must not alter the actual multimodal model request.
    image_url = (
        "data:image/png;base64,"
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4z8AAAAMBAQDJ/pLvAAAAAElFTkSuQmCC"
    )
    messages = [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": "What is on screen?"},
                {"type": "image_url", "image_url": {"url": image_url}},
            ],
        }
    ]
    tools = [
        {
            "type": "function",
            "function": {
                "name": "computer_action",
                "description": "Interact with the computer",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "action": {"type": "string", "enum": ["click", "type"]},
                        "coordinates": {
                            "type": "array",
                            "items": {"type": "integer"},
                        },
                    },
                    "required": ["action"],
                    "additionalProperties": False,
                },
            },
        }
    ]
    expected = json.loads(
        json.dumps({"model": "model", "messages": messages, "tools": tools})
    )
    log = sanitize({"messages": messages, "tools": tools})
    assert log["messages"][0]["content"][1]["image_url"]["url"] != image_url
    requests: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=SUCCESS)

    async def main() -> None:
        async with httpx.AsyncClient(
            base_url="https://example.test", transport=httpx.MockTransport(handle)
        ) as http:
            provider = OpenRouterProvider(http, "model")
            assert await provider.complete(messages, tools) == MESSAGE

    asyncio.run(main())
    assert len(requests) == 1
    body = json.loads(requests[0].content)
    assert body == expected
    outgoing = body["messages"][0]["content"][1]["image_url"]["url"]
    media, encoded = outgoing.split(",", 1)
    assert media == "data:image/png;base64"
    png = base64.b64decode(encoded, validate=True)
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    assert struct.unpack(">II", png[16:24]) == (1, 1)
    # Validate the transmitted PNG contents, not merely its data-URL prefix.
    offset = 8
    pixels = b""
    while offset < len(png):
        length = struct.unpack(">I", png[offset : offset + 4])[0]
        kind = png[offset + 4 : offset + 8]
        data = png[offset + 8 : offset + 8 + length]
        checksum = struct.unpack(">I", png[offset + 8 + length : offset + 12 + length])[
            0
        ]
        assert zlib.crc32(kind + data) == checksum
        if kind == b"IDAT":
            pixels += data
        offset += 12 + length
    assert zlib.decompress(pixels) == b"\x00\xff\x00\x00"


@pytest.mark.parametrize("status", [200, 429])
def test_retry_after(status: int) -> None:
    # Rate limits in either HTTP or response JSON honor the server's delay.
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
    # Authentication and malformed HTML errors fail without retry or call accounting.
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
    # Transport and retryable status failures stop at the configured backoff limit.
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


def test_browser_code_images_and_matching_results_remain_chat_completions() -> None:
    # Browser-code tool results and images remain intact in chat-completions requests.
    from harness.browser_code import TOOLS

    image_url = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4z8AAAAMBAQDJ/pLvAAAAAElFTkSuQmCC"
    submitted = (
        "await page.get_by_role('button', name='Submit').click()\nawait observe()"
    )
    messages: list[dict[str, Any]] = [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": "Synthetic task"},
                {"type": "image_url", "image_url": {"url": image_url}},
            ],
        },
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "block-1",
                    "type": "function",
                    "function": {
                        "name": "execute_browser_code",
                        "arguments": json.dumps({"code": submitted}),
                    },
                }
            ],
        },
        {
            "role": "tool",
            "tool_call_id": "block-1",
            "content": json.dumps(
                {
                    "status": "returned",
                    "untrusted_worker_output": True,
                    "application_success": None,
                }
            ),
        },
        {
            "role": "user",
            "content": [{"type": "image_url", "image_url": {"url": image_url}}],
        },
    ]
    expected = json.loads(
        json.dumps({"model": "synthetic-model", "messages": messages, "tools": TOOLS})
    )
    # Logs omit image data while the mocked outgoing request retains the full history.
    safe_log = sanitize({"messages": messages, "tools": TOOLS})
    assert "data:image/" not in json.dumps(safe_log)
    requests: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=SUCCESS)

    async def main() -> None:
        async with httpx.AsyncClient(
            base_url="https://example.test", transport=httpx.MockTransport(handle)
        ) as http:
            provider = OpenRouterProvider(http, "synthetic-model")
            await provider.complete(messages, TOOLS)

    asyncio.run(main())
    assert len(requests) == 1 and requests[0].url.path == "/chat/completions"
    body = json.loads(requests[0].content)
    assert body == expected
    assert (
        body["messages"][2]["tool_call_id"]
        == body["messages"][1]["tool_calls"][0]["id"]
    )
    assert body["messages"][3]["content"][0]["image_url"]["url"] == image_url


@pytest.mark.parametrize(
    "header", ["Wed, 21 Oct 2026 07:28:00 GMT", "soon", "nan", "-1"]
)
def test_unusable_retry_after_falls_back_to_backoff(header: str) -> None:
    sleeps: list[float] = []

    async def sleep(delay: float) -> None:
        sleeps.append(delay)

    def handle(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, text="slow down", headers={"Retry-After": header})

    async def main() -> None:
        async with httpx.AsyncClient(
            base_url="https://example.test", transport=httpx.MockTransport(handle)
        ) as http:
            provider = OpenRouterProvider(http, "model", backoff=0.5, sleep=sleep)
            with pytest.raises(ProviderError, match="gave up after 3 attempts"):
                await provider.complete([], [])

    asyncio.run(main())
    assert sleeps == [0.5, 1.0]


@pytest.mark.parametrize("body", [{}, {"choices": []}, {"choices": None}])
def test_reply_without_a_message_is_a_provider_error(body: dict[str, Any]) -> None:
    async def main() -> None:
        async with httpx.AsyncClient(
            base_url="https://example.test",
            transport=httpx.MockTransport(lambda _: httpx.Response(200, json=body)),
        ) as http:
            provider = OpenRouterProvider(http, "model")
            with pytest.raises(ProviderError, match="reply has no message"):
                await provider.complete([], [])
            assert provider.calls == []

    asyncio.run(main())


def test_every_try_is_kept_without_the_key(monkeypatch: pytest.MonkeyPatch) -> None:
    # A server that repeats the request's key in its error must not put it in a file.
    key = "synthetic-server-key"
    monkeypatch.setenv("TEST_API_KEY", key)
    answers = [
        httpx.Response(500, text=f"refused {key}"),
        httpx.Response(
            200,
            json={
                "id": "request-1",
                "model": "model-that-answered",
                "choices": [{"message": MESSAGE, "finish_reason": "stop"}],
            },
        ),
        httpx.Response(401, text=f"refused {key}"),
    ]

    async def sleep(delay: float) -> None:
        pass

    async def main() -> OpenRouterProvider:
        async with httpx.AsyncClient(
            base_url="https://example.test",
            transport=httpx.MockTransport(lambda _: answers.pop(0)),
        ) as http:
            provider = OpenRouterProvider(http, "model", sleep=sleep)
            await provider.complete([], [])
            with pytest.raises(ProviderError):
                await provider.complete([], [])
            return provider

    provider = asyncio.run(main())
    (call,), (failed,) = provider.calls, provider.failed_calls
    assert call["request_id"] == "request-1"
    assert call["model"] == "model-that-answered"
    assert call["finish_reason"] == "stop"
    assert [one["wait_seconds"] for one in call["tries"]] == [1.0, None]
    assert "500" in call["tries"][0]["error"] and call["tries"][1]["error"] is None
    assert "401" in failed["error"] and len(failed["tries"]) == 1
    assert key not in json.dumps([call, failed])
