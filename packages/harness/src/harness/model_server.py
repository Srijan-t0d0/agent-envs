"""Ask a model on any OpenAI-compatible server, such as a trainer's own vLLM."""

import os
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass, fields
from typing import Any
from urllib.parse import urlsplit

import httpx

from harness.openrouter import OpenRouterProvider

# Optional: many private servers take no key. It is never a setting, so never saved.
KEY_NAME = "MODEL_SERVER_API_KEY"


@dataclass(frozen=True, kw_only=True)
class ModelServer:
    url: str  # up to and including /v1
    model: str

    def __post_init__(self) -> None:
        parts = urlsplit(self.url)
        if parts.scheme not in {"http", "https"} or not parts.hostname:
            raise ValueError("a model server needs an http or https URL")
        # The URL is saved with the attempt, so it must not carry a key.
        if "@" in parts.netloc or parts.query or parts.fragment:
            raise ValueError(f"put the model server's key in {KEY_NAME}, not its URL")
        if not self.model:
            raise ValueError("a model server needs the model's name")

    @classmethod
    def read(cls, value: Any) -> "ModelServer | None":
        """Unknown keys are refused, so a key or password cannot be saved."""
        if value is None:
            return None
        if not isinstance(value, dict) or set(value) - {f.name for f in fields(cls)}:
            raise ValueError("unknown model server settings")
        return cls(**value)


class ModelServerProvider(OpenRouterProvider):
    name = "The model server"
    default_provider = "model server"


def server_key() -> dict[str, str]:
    """The key as an environment for another process; empty when there is none."""
    key = os.environ.get(KEY_NAME)
    return {KEY_NAME: key} if key else {}


@asynccontextmanager
async def open_model_server(
    server: ModelServer, *, timeout: float
) -> AsyncGenerator[ModelServerProvider]:
    key = os.environ.get(KEY_NAME)
    async with httpx.AsyncClient(
        base_url=server.url,
        headers={"Authorization": f"Bearer {key}"} if key else {},
        timeout=timeout,
    ) as http:
        yield ModelServerProvider(http, server.model)
