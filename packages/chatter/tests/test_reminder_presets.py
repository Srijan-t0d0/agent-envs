"""Parity batch 2 (D6): the More actions › Add a reminder presets parse."""

from datetime import UTC, datetime

import pytest

from chatter.saved import parse_time
from chatter.wire import ApiError

# Wednesday 2026-12-09 15:30 local, user at UTC-8.
OFFSET = -8 * 3600
NOW = int(datetime(2026, 12, 9, 15, 30, tzinfo=UTC).timestamp()) - OFFSET


def local(epoch: int) -> datetime:
    return datetime.fromtimestamp(epoch + OFFSET, UTC)


def test_menu_presets() -> None:
    assert parse_time("in 30 minutes", NOW, OFFSET) == NOW + 1800
    assert parse_time("in 1 hour", NOW, OFFSET) == NOW + 3600
    assert parse_time("in 3 hours", NOW, OFFSET) == NOW + 3 * 3600
    assert local(parse_time("tomorrow at 9am", NOW, OFFSET)) == datetime(
        2026, 12, 10, 9, 0, tzinfo=UTC
    )
    assert local(parse_time("monday at 9am", NOW, OFFSET)) == datetime(
        2026, 12, 14, 9, 0, tzinfo=UTC
    )


def test_weekday_is_never_today() -> None:
    assert local(parse_time("wednesday at 9am", NOW, OFFSET)) == datetime(
        2026, 12, 16, 9, 0, tzinfo=UTC
    )
    assert local(parse_time("next friday at 5:15 pm", NOW, OFFSET)) == datetime(
        2026, 12, 11, 17, 15, tzinfo=UTC
    )
    with pytest.raises(ApiError):
        parse_time("someday at 9am", NOW, OFFSET)
