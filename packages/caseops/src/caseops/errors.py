"""Domain errors with stable codes and actionable hints."""

from typing import ClassVar


class DomainError(Exception):
    code: ClassVar[str]
    hint: str

    def __init__(self, message: str, hint: str) -> None:
        super().__init__(message)
        self.hint = hint


class NotFound(DomainError):
    code = "not_found"


class TicketLocked(DomainError):
    code = "ticket_locked"


class InvalidValue(DomainError):
    code = "invalid_value"


class NoChange(DomainError):
    code = "no_change"


class OverRefund(DomainError):
    code = "over_refund"


class OverLimit(DomainError):
    code = "over_limit"


class CannotMerge(DomainError):
    code = "cannot_merge"


class NoOrder(DomainError):
    code = "no_order"
