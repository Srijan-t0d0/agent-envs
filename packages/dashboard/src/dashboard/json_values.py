"""Takes typed values out of JSON that may be missing fields or have wrong types."""

import json
import math
from datetime import UTC, datetime
from typing import Any

MAX_TEXT_LENGTH = 200_000


def nested_value(document: Any, *keys: str) -> Any:
    """document[key1][key2]..., or None as soon as something is missing."""
    for key in keys:
        if not isinstance(document, dict):
            return None
        document = document.get(key)
    return document


def text_or_none(value: Any) -> str | None:
    """The text, shortened if very long; None when it is blank or not text."""
    return shorten(value) if isinstance(value, str) and value.strip() else None


def number_or_none(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value) if math.isfinite(value) else None


def time_or_none(value: Any) -> datetime | None:
    """A time in UTC. Harbor writes some job times in local time, without a zone."""
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value).astimezone(UTC)
    except ValueError:
        return None


def readable_text(value: Any) -> str:
    """Text as it is; anything else as indented JSON."""
    if isinstance(value, str):
        return shorten(value)
    return shorten(json.dumps(value, indent=2, ensure_ascii=False))


def parse_json(value: Any) -> Any:
    """Tools send objects and lists as JSON text; any other text stays as it is."""
    if not isinstance(value, str) or not value.lstrip().startswith(("{", "[")):
        return value
    try:
        return json.loads(value)
    except ValueError:
        return value


def shorten_texts(value: Any) -> Any:
    """The same JSON value, with every very long text in it shortened."""
    if isinstance(value, str):
        return shorten(value)
    if isinstance(value, list):
        return [shorten_texts(item) for item in value]
    if isinstance(value, dict):
        return {name: shorten_texts(item) for name, item in value.items()}
    return value


def shorten(text: str) -> str:
    hidden_length = len(text) - MAX_TEXT_LENGTH
    if hidden_length <= 0:
        return text
    return f"{text[:MAX_TEXT_LENGTH]}\n[{hidden_length} more characters not shown]"
