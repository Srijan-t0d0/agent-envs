"""Upload an attempt's folder while the attempt runs."""

from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from pathlib import Path

from rollout_engine.evidence.repeated import repeated
from rollout_engine.evidence.store import EvidenceStore

UPLOAD_SECONDS = 5


@asynccontextmanager
async def folder_kept_uploaded(
    store: EvidenceStore,
    attempt_id: str,
    folder: Path,
    report_failure: Callable[[Exception], None],
) -> AsyncGenerator[None]:
    """Report only a failure of the last upload: it makes up for any earlier one."""
    last_failure: Exception | None = None

    async def upload() -> None:
        nonlocal last_failure
        last_failure = None
        try:
            await store.save_folder(attempt_id, folder)
        except Exception as error:
            last_failure = error
            raise

    try:
        async with repeated("uploading", upload, wait_seconds=UPLOAD_SECONDS):
            yield
    finally:
        if last_failure is not None:
            report_failure(last_failure)
