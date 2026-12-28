"""Calls the tests share: one Web API call, one private route, one clock step."""

import asyncio
from typing import Any, Protocol

from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlmodel.ext.asyncio.session import AsyncSession

from chatter.scheduling import advance_clock

GEN_ROOT = "1793444400.000200"  # a seeded thread root in #general


class Response(Protocol):
    """TestClient and httpx.AsyncClient return different response classes."""

    def json(self) -> Any: ...


def json_reply(response: Response) -> dict[str, Any]:
    body: dict[str, Any] = response.json()
    return body


def call(client: TestClient, who: str, method: str, **data: Any) -> dict[str, Any]:
    return json_reply(
        client.post(
            f"/api/{method}", headers={"Authorization": f"Bearer xoxp-{who}"}, data=data
        )
    )


def ui_call(
    client: TestClient,
    user: str,
    path: str,
    body: dict[str, Any] | None = None,
    **params: Any,
) -> dict[str, Any]:
    headers = {"Authorization": f"Bearer xoxp-{user}"}
    if body is None:
        return json_reply(client.get(path, headers=headers, params=params))
    return json_reply(client.post(path, headers=headers, json=body))


def advance(world_url: str, seconds: int) -> None:
    async def run() -> None:
        engine = create_async_engine(world_url)
        try:
            async with async_sessionmaker(engine, class_=AsyncSession)() as session:
                await advance_clock(session, seconds)
        finally:
            await engine.dispose()

    asyncio.run(run())
