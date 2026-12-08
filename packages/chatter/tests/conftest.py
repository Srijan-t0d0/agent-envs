"""Each database-backed test owns a disposable seeded world."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from chatter.api import create_app
from chatter.world import drop_world, fresh_world


@pytest.fixture
def world_url() -> Iterator[str]:
    url = fresh_world(prune_templates=False)
    try:
        yield url
    finally:
        drop_world(url)


@pytest.fixture
def client(world_url: str) -> Iterator[TestClient]:
    with TestClient(create_app(world_url)) as client:
        yield client
