"""Response deadlines, terminal statuses, and policy input validation."""

from datetime import UTC, datetime, timedelta, timezone

import pytest

from caseops.policy import is_overdue

CREATED_AT = datetime(2026, 9, 15, 12, tzinfo=UTC)
IST = timezone(timedelta(hours=5, minutes=30))


@pytest.mark.parametrize(
    "priority,hours", [("urgent", 4), ("high", 24), ("normal", 72), ("low", 168)]
)
@pytest.mark.parametrize("status", ["open", "pending", "closed", "merged"])
@pytest.mark.parametrize("delta", [-1, 0, 1])
def test_deadline(priority: str, hours: int, status: str, delta: int) -> None:
    clock = CREATED_AT + timedelta(hours=hours, microseconds=delta)
    assert is_overdue(status, priority, CREATED_AT, clock) == (
        status in {"open", "pending"} and delta > 0
    )


@pytest.mark.parametrize(
    "created_offset,clock_offset", [(True, False), (False, True), (True, True)]
)
@pytest.mark.parametrize("delta", [-1, 0, 1])
def test_offset_timestamps(
    created_offset: bool, clock_offset: bool, delta: int
) -> None:
    created = CREATED_AT.astimezone(IST) if created_offset else CREATED_AT
    clock = CREATED_AT + timedelta(hours=4, microseconds=delta)
    if clock_offset:
        clock = clock.astimezone(IST)
    assert is_overdue("open", "urgent", created, clock) == (delta > 0)


@pytest.mark.parametrize(
    "naive_created,naive_clock", [(True, False), (False, True), (True, True)]
)
def test_reject_naive_timestamps(naive_created: bool, naive_clock: bool) -> None:
    created = CREATED_AT.replace(tzinfo=None) if naive_created else CREATED_AT
    clock = CREATED_AT.replace(tzinfo=None) if naive_clock else CREATED_AT
    with pytest.raises(ValueError, match="timezone-aware"):
        is_overdue("open", "urgent", created, clock)


def test_reject_unknown_priority() -> None:
    with pytest.raises(ValueError, match="unknown priority"):
        is_overdue("open", "critical", CREATED_AT, CREATED_AT)
