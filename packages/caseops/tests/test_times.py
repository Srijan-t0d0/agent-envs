"""UTC timestamp formatting and parsing."""

from datetime import UTC, datetime, timedelta, timezone

import pytest

from caseops.times import format_utc, parse_utc


def test_utc_conversion() -> None:
    utc = datetime(2026, 9, 15, 12, tzinfo=UTC)
    offset = utc.astimezone(timezone(timedelta(hours=5, minutes=30)))
    text = "2026-09-15T12:00:00Z"
    assert format_utc(utc) == format_utc(offset) == text
    for value in (text, "2026-09-15T17:30:00+05:30"):
        parsed = parse_utc(value)
        assert parsed == utc
        assert parsed.tzinfo is UTC
    precise = utc.replace(microsecond=123456)
    assert format_utc(precise) == "2026-09-15T12:00:00Z"


def test_reject_naive_and_invalid_values() -> None:
    with pytest.raises(ValueError):
        format_utc(datetime(2026, 9, 15, 12))
    for text in ("2026-09-15T12:00:00", "2026-09-15", "not a timestamp"):
        with pytest.raises(ValueError):
            parse_utc(text)
