"""What a program in a pod prints must arrive whole."""

import asyncio
from typing import Any

import pytest

from rollout_engine import cluster
from rollout_engine.settings import ClusterSettings


class LateConnection:
    """The last output and the end arrive while the error output is being read."""

    returncode = 0

    def __init__(self) -> None:
        self.waiting = {cluster.STDOUT: b"first "}
        self.open = True

    def update(self, timeout: float) -> None:
        pass

    def read_channel(self, channel: int) -> bytes:
        if channel == cluster.STDERR and self.open:
            self.waiting[cluster.STDOUT] = b"last"
            self.open = False
        return self.waiting.pop(channel, b"")

    def is_open(self) -> bool:
        return self.open

    def close(self) -> None:
        pass


def test_the_last_output_is_not_lost(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cluster.Cluster, "_connect", lambda self: None)
    monkeypatch.setattr(cluster, "stream", lambda *args, **options: LateConnection())
    settings = ClusterSettings(context="none", registry="none")
    printed: list[Any] = []

    async def run() -> int:
        pod = cluster.Cluster(settings, "attempt")
        return await pod.run(
            *("main", "tar"), write=printed.append, write_error=lambda data: None
        )

    assert asyncio.run(run()) == 0
    assert b"".join(printed) == b"first last"
