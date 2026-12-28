"""Shared handler argument checks."""

from typing import Any

from chatter.wire import ApiError, ts_key


def require(args: dict[str, Any], name: str) -> Any:
    value = args.get(name)
    if value is None or value == "":
        raise ApiError("missing_argument")
    return value


def boolean_argument(args: dict[str, Any], key: str) -> bool:
    value = args.get(key, False)
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value in ("true", "false", "1", "0"):
        return value in ("true", "1")
    raise ApiError("invalid_arguments")


def page_limit(args: dict[str, Any]) -> int:
    value = args.get("limit", 100)
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise ApiError("invalid_limit")
    try:
        return max(1, min(int(value), 999))
    except ValueError as exc:
        raise ApiError("invalid_limit") from exc


def page_cursor(args: dict[str, Any]) -> str:
    value = args.get("cursor", "")
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ApiError("invalid_cursor")
    return value


def validate_text(value: str, error: str) -> None:
    # PostgreSQL text cannot represent NUL or unpaired Unicode surrogates.
    try:
        value.encode("utf-8")
        if "\0" in value:
            raise ValueError("NUL in text")
    except ValueError as exc:
        raise ApiError(error) from exc


def timestamp_value(value: Any, error: str) -> int:
    if not isinstance(value, str):
        raise ApiError(error)
    try:
        seconds, micros = ts_key(value)
        timestamp = seconds * 1_000_000 + micros
        if timestamp > 2**63 - 1:
            raise ValueError("Timestamp out of range")
        return timestamp
    except ValueError as exc:
        raise ApiError(error) from exc
