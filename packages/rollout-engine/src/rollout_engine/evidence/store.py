"""Where attempts' evidence goes when it must outlive this machine."""

from abc import ABC, abstractmethod
from pathlib import Path

from rollout_engine.receipt import Message


class EvidenceStore(ABC):
    @abstractmethod
    async def save_folder(self, attempt_id: str, folder: Path) -> None:
        """Save what changed since the last time; raise if anything was not saved.

        A receipt that says "terminal" is saved only after everything else.
        """

    @abstractmethod
    async def save_monitor(self, run_name: str, folder: Path) -> None:
        """Save what changed in the folder that is about all of a run's attempts."""

    @abstractmethod
    async def load_result(self, attempt_id: str) -> Message | None:
        """The receipt of a finished attempt, or None if it is not known to have ended."""


def open_evidence_store(bucket: str | None) -> EvidenceStore | None:
    if bucket is None:
        return None
    # The S3 client is an optional part of this package.
    from rollout_engine.evidence.s3_store import S3EvidenceStore

    return S3EvidenceStore.connect(bucket)
