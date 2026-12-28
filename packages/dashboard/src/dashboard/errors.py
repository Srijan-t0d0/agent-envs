"""Failures that a route turns into an answer for the reader."""


class NotFoundError(Exception):
    pass


class InvalidJobError(Exception):
    """The text says what to change about the job."""
