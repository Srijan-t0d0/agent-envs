"""Slack timestamp and cursor primitives; no HTTP or world state."""

import base64
import re
from typing import Any


class ApiError(Exception):
    """A Slack API failure code and extra response fields."""

    def __init__(self, code: str, **fields: Any) -> None:
        super().__init__(code)
        self.code = code
        self.fields = fields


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
        # Integer microseconds avoid float rounding and naturally carry seconds.
        now_us = max(now_us, seconds * 1_000_000 + micros + 1)
    if now_us < 0:
        raise ValueError("Unix microseconds must be nonnegative")
    seconds, micros = divmod(now_us, 1_000_000)
    return f"{seconds}.{micros:06d}"


def cursor_from(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode()).decode("ascii")


def cursor_text(cursor: str) -> str:
    """The text inside a cursor; ValueError when it is not URL-safe base64."""
    # b64decode also accepts + and /; enforce the URL-safe alphabet first.
    if re.fullmatch(r"[A-Za-z0-9_-]+={0,2}", cursor) is None:
        raise ValueError("Invalid URL-safe base64")
    return base64.b64decode(cursor, altchars=b"-_", validate=True).decode()


def encode_cursor(ts: str) -> str:
    ts_key(ts)
    return cursor_from(f"ts:{ts}")


def decode_cursor(cursor: str) -> str:
    try:
        kind, ts = cursor_text(cursor).split(":", 1)
        if kind != "ts":
            raise ValueError("Unknown cursor kind")
        ts_key(ts)
        return ts
    except ValueError as exc:
        raise ApiError("invalid_cursor") from exc


def history_page(
    messages: list[dict[str, Any]], cursor: str | None, limit: int = 100
) -> tuple[list[dict[str, Any]], str]:
    """The cursor names the next message, not an offset into a changing list."""
    ordered = sorted(messages, key=lambda message: ts_key(message["ts"]), reverse=True)
    start = 0
    if cursor is not None and cursor != "":
        key = ts_key(decode_cursor(cursor))
        # Resume inclusively at the named message, regardless of newer inserts.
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
    # The cursor names the first unread message, not the last returned one.
    next_cursor = encode_cursor(ordered[end]["ts"]) if end < len(ordered) else ""
    return ordered[start:end], next_cursor
