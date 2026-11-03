"""UTC timestamps stored as ISO-8601 text, e.g. 2026-09-15T12:00:00Z."""

from datetime import UTC, datetime


def parse_utc(text: str) -> datetime:
    """Parse stored text into an aware datetime in UTC."""
    moment = datetime.fromisoformat(text)
    if moment.utcoffset() is None:
        raise ValueError("Timestamp must include a UTC offset")
    return moment.astimezone(UTC)


def format_utc(moment: datetime) -> str:
    """Format an aware datetime as stored text, converted to UTC."""
    if moment.utcoffset() is None:
        raise ValueError("Datetime must be timezone-aware")
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
