"""Chatter compatibility layer for the shared loopback runtime."""

from typing import override

from harness.loopback_runtime import CANARY_PROBE, CONNECTION_PROBE, LoopbackContainer
from harness.provider import Message

__all__ = ["CANARY_PROBE", "CONNECTION_PROBE", "ChatterContainer"]


class ChatterContainer(LoopbackContainer):
    @override
    async def checkpoint(self) -> Message:
        return {"verification": "external_sql_pending"}
