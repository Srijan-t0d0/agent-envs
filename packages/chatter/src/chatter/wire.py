"""Slack timestamp and cursor primitives; no HTTP or world state."""

import base64
import binascii
import re
from typing import Any


class ApiError(Exception):
    """A Slack API failure code, serialized by the eventual HTTP adapter."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def ts_key(ts: str) -> tuple[int, int]:
    """Parse a timestamp without float rounding or lexicographic ordering."""
    if re.fullmatch(r"[0-9]+\.[0-9]{6}", ts) is None:
        raise ValueError(f"Invalid Slack timestamp: {ts!r}")
    seconds, micros = ts.split(".")
    return int(seconds), int(micros)


def make_ts(now_us: int, last: str | None) -> str:
    """Issue increasing timestamps even when the clock freezes or goes back."""
    if last is not None:
        seconds, micros = ts_key(last)
        now_us = max(now_us, seconds * 1_000_000 + micros + 1)
    if now_us < 0:
        raise ValueError("Unix microseconds must be nonnegative")
    seconds, micros = divmod(now_us, 1_000_000)
    return f"{seconds}.{micros:06d}"


def encode_cursor(ts: str) -> str:
    ts_key(ts)
    return base64.urlsafe_b64encode(f"ts:{ts}".encode()).decode("ascii")


def decode_cursor(cursor: str) -> str:
    try:
        if re.fullmatch(r"[A-Za-z0-9_-]+={0,2}", cursor) is None:
            raise ValueError("Invalid URL-safe base64")
        decoded = base64.b64decode(cursor, altchars=b"-_", validate=True).decode(
            "utf-8"
        )
        kind, ts = decoded.split(":", 1)
        if kind != "ts":
            raise ValueError("Unknown cursor kind")
        ts_key(ts)
        return ts
    except (ValueError, binascii.Error) as exc:
        raise ApiError("invalid_cursor") from exc


def history_page(
    messages: list[dict[str, Any]], cursor: str | None, limit: int = 100
) -> tuple[list[dict[str, Any]], str]:
    """The cursor names the next message, not an offset into a changing list."""
    ordered = sorted(messages, key=lambda message: ts_key(message["ts"]), reverse=True)
    start = 0
    if cursor is not None and cursor != "":
        key = ts_key(decode_cursor(cursor))
        start = next(
            (
                index
                for index, message in enumerate(ordered)
                if ts_key(message["ts"]) == key
            ),
            -1,
        )
        if start == -1:
            raise ApiError("invalid_cursor")
    end = start + max(1, min(limit, 999))
    next_cursor = encode_cursor(ordered[end]["ts"]) if end < len(ordered) else ""
    return ordered[start:end], next_cursor
