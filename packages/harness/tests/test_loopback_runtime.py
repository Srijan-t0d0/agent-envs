import asyncio
import json
from types import SimpleNamespace
from typing import Any, cast

import httpx
import pytest

from harness.loopback_runtime import LoopbackContainer


def test_relay_does_not_persist_backend_cookies(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requests: list[httpx.Request] = []
    replies: list[bytes] = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, headers={"Set-Cookie": "session=secret; Path=/"})

    original = httpx.AsyncClient

    def client(**kwargs: Any) -> httpx.AsyncClient:
        return original(transport=httpx.MockTransport(respond), **kwargs)

    class Sink:
        def write(self, data: bytes) -> None:
            replies.append(data)

        async def drain(self) -> None:
            pass

    async def run() -> None:
        runtime = LoopbackContainer(
            "sha256:" + "a" * 64,
            "http://127.0.0.1:3000/",
            "rollout-" + "b" * 32 + "-code",
        )
        source = asyncio.StreamReader()
        request = {
            "path": "/",
            "method": "GET",
            "body": "",
            "content_type": None,
            "origin": None,
        }
        source.feed_data((json.dumps(request).encode() + b"\n") * 2)
        source.feed_eof()
        runtime.relay_process = cast(
            asyncio.subprocess.Process, SimpleNamespace(stdout=source, stdin=Sink())
        )
        await runtime.forward()

    monkeypatch.setattr("harness.loopback_runtime.httpx.AsyncClient", client)
    asyncio.run(run())
    assert len(requests) == len(replies) == 2
    assert all("cookie" not in request.headers for request in requests)
