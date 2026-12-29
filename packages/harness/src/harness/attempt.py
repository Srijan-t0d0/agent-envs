"""What the screenshot, browser-code and desktop loops share around each decision."""

import asyncio
import hashlib
import json
import math
import time
from collections.abc import Awaitable, Coroutine
from datetime import UTC, datetime
from typing import Any

from harness.protocol import ProtocolError, decision, decision_snapshot
from harness.provider import Message, Provider


def check_limits(action_limit: int, *seconds: float) -> None:
    if type(action_limit) is not int or action_limit < 1:
        raise ValueError("action_limit must be a positive integer")
    if any(not math.isfinite(limit) or limit <= 0 for limit in seconds):
        raise ValueError("timeouts must be finite and positive")


def total_cost(usages: list[Any], decisions: int) -> float | None:
    """A total only when every decision has a known finite cost."""
    costs = [usage.get("cost") if isinstance(usage, dict) else None for usage in usages]
    known: list[float] = [
        cost
        for cost in costs
        if isinstance(cost, (int, float))
        and not isinstance(cost, bool)
        and math.isfinite(cost)
    ]
    if known and len(known) == len(costs) == decisions:
        return sum(known)
    return None


class ProviderCalls:
    """The calls one attempt made, even on a provider reused across attempts."""

    def __init__(self, provider: Provider) -> None:
        self.provider = provider
        self.start = len(getattr(provider, "calls", []))
        self.failed_start = len(getattr(provider, "failed_calls", []))

    def rows(self) -> list[Message]:
        return [
            {
                **call,
                "provider": call.get("provider"),
                "usage": call.get("usage") or None,
            }
            for call in getattr(self.provider, "calls", [])[self.start :]
        ]

    def for_decision(self, number: int) -> Message | None:
        """None unless a completed call really belongs to this decision."""
        rows = self.rows()
        return rows[-1] if len(rows) == number else None

    def totals(self, decisions: int) -> Message:
        rows = self.rows()
        usages = [row["usage"] for row in rows]
        # The decisions keep the tokens; thousands of them would bury a summary.
        facts = [
            {name: value for name, value in row.items() if name != "tokens"}
            for row in rows
        ]
        return {
            "provider_calls": facts,
            "failed_provider_calls": getattr(self.provider, "failed_calls", [])[
                self.failed_start :
            ],
            "usage": usages or None,
            "cost_usd": total_cost(usages, decisions),
        }


def describe_provider(provider: Provider) -> Message:
    return {
        "model": getattr(provider, "model", None),
        "provider_class": type(provider).__name__,
        "routing": getattr(provider, "routing", None),
    }


class Attempt:
    """One attempt's clock, conversation, summary and unfinished decision.

    phase names the work in progress, so that a failure can say where it happened.
    active is the decision row to save if that work is interrupted.
    """

    def __init__(
        self, provider: Provider, summary: Message, *, timeout: float, phase: str
    ) -> None:
        self.provider = provider
        self.calls = ProviderCalls(provider)
        self.summary = summary
        self.phase = phase
        self.messages: list[Message] = []
        self.active: Message | None = None
        self.cancelled = False
        self.start = time.monotonic()
        self.deadline = self.start + timeout
        self.decision_start = self.start

    async def bounded[T](self, awaitable: Awaitable[T], cap: float) -> T:
        """Stop at the operation's own cap or the attempt's deadline, if sooner."""
        async with asyncio.timeout(max(0, min(cap, self.deadline - time.monotonic()))):
            return await awaitable

    def overdue(self) -> bool:
        """Whether a timeout just now was the attempt's deadline, give or take 50 ms."""
        return time.monotonic() >= self.deadline - 0.05

    def begin(self, number: int, **fields: Any) -> Message:
        self.summary["decisions"] = number
        self.decision_start = time.monotonic()
        self.active = {
            "decision": number,
            "started_at": datetime.now(UTC).isoformat(),
            "execution": {"status": "not_dispatched"},
            **fields,
        }
        return self.active

    async def ask(
        self,
        step: Message,
        tools: list[Message],
        cap: float,
        *,
        max_bytes: int | None = None,
    ) -> list[Message]:
        """Get one reply, keep a safe copy of it, and return its valid tool calls."""
        self.phase = "provider"
        reply = await self.bounded(self.provider.complete(self.messages, tools), cap)
        step["provider_seconds"] = time.monotonic() - self.decision_start
        self.phase = "protocol"
        step["reply"] = decision_snapshot(reply)
        if max_bytes is not None:
            refuse_oversized(step, max_bytes)
        normalized, calls = decision(reply)
        step["reply"] = normalized
        self.messages.append(normalized)
        return calls

    def answer(
        self, step: Message, calls: list[Message], content: str | list[str]
    ) -> None:
        """Every call needs an answer, including each one in a refused reply."""
        contents = [content] * len(calls) if isinstance(content, str) else content
        step["tool_results"] = [
            {"role": "tool", "tool_call_id": call["id"], "content": text}
            for call, text in zip(calls, contents, strict=True)
        ]
        self.messages.extend(step["tool_results"])

    def end_decision(self) -> Message:
        """The active decision, timed and ready to save."""
        assert self.active is not None
        step, self.active = self.active, None
        step["duration_seconds"] = self.decision_seconds()
        return step

    def decision_seconds(self) -> float:
        return time.monotonic() - self.decision_start

    def interrupted_decision(self) -> Message | None:
        """The decision that never ended, with the reason; None if there is none."""
        if self.active is None:
            return None
        step, self.active = self.active, None
        step["terminal_error"] = (
            self.summary.get("error") or self.summary["stop_reason"]
        )
        return step

    def cancel(self) -> None:
        self.cancelled = True
        self.summary["stop_reason"] = "cancelled"

    def fail(self, stop_reason: str, error: Exception) -> None:
        self.summary["stop_reason"] = stop_reason
        self.summary["error"] = {"phase": self.phase, "type": type(error).__name__}

    def add_totals(self) -> None:
        self.summary.update(self.calls.totals(self.summary["decisions"]))

    async def finish(self, finalize: Coroutine[Any, Any, None]) -> None:
        """Run finalize to its end even if the caller cancels again meanwhile."""
        finalizer = asyncio.create_task(finalize)
        while True:
            try:
                await asyncio.shield(finalizer)
                break
            except asyncio.CancelledError:
                self.cancel()
        self.summary["duration_seconds"] = time.monotonic() - self.start


def refuse_oversized(step: Message, max_bytes: int) -> None:
    """Keep only the size and hash of a reply too large to save or send again."""
    encoded = json.dumps(step["reply"], ensure_ascii=False).encode()
    if len(encoded) > max_bytes:
        step["reply"] = {
            "oversized": True,
            "bytes": len(encoded),
            "sha256": hashlib.sha256(encoded).hexdigest(),
        }
        raise ProtocolError("provider decision limit")
