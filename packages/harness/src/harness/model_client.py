"""Open a paid model provider; the key stays in this process's HTTP client."""

import os
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

import httpx

from harness.openai import OpenAIProvider
from harness.openrouter import OpenRouterProvider


@dataclass(frozen=True)
class Service:
    provider: type[OpenRouterProvider]
    url: str
    key_name: str


SERVICES = {
    "openrouter": Service(
        OpenRouterProvider, "https://openrouter.ai/api/v1", "OPENROUTER_API_KEY"
    ),
    "openai": Service(OpenAIProvider, "https://api.openai.com/v1", "OPENAI_API_KEY"),
}


def key_or_exit(name: str = "openrouter") -> str:
    """For command lines: the service's key from the environment."""
    key_name = SERVICES[name].key_name
    key = os.environ.get(key_name, "")
    if not key:
        raise SystemExit(f"{key_name} is not set")
    return key


def pinned(host: str | None) -> dict[str, Any] | None:
    """OpenRouter routing to one host, with no fallback to another."""
    if host is None or host == "":
        return None
    return {"only": [host], "allow_fallbacks": False}


@asynccontextmanager
async def open_provider(
    model: str,
    key: str,
    *,
    timeout: float,
    name: str = "openrouter",
    routing: dict[str, Any] | None = None,
) -> AsyncGenerator[OpenRouterProvider]:
    service = SERVICES[name]
    async with httpx.AsyncClient(
        base_url=service.url,
        headers={"Authorization": f"Bearer {key}"},
        timeout=timeout,
    ) as http:
        yield service.provider(http, model, routing=routing)
