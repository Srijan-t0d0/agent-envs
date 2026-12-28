"""Failures of the isolation around untrusted code, and of the worker inside it."""


class IsolationError(Exception):
    pass


class WorkerError(Exception):
    pass


class WorkerProtocolError(WorkerError):
    pass


class WorkerOutputError(WorkerError):
    pass
