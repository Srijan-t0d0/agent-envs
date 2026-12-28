"""Follows jobs on disk while clients are listening, and yields their changes."""

import asyncio
from collections import defaultdict
from collections.abc import AsyncIterator

from dashboard.errors import NotFoundError
from dashboard.job_feed import JobFeed
from dashboard.job_store import JobStore
from dashboard.models import JobEvent

SECONDS_BETWEEN_READS = 1.0


class JobEventStream:
    def __init__(self, store: JobStore) -> None:
        self.store = store
        self.feeds: dict[str, JobFeed] = defaultdict(JobFeed)

    async def refresh(self, job_id: str) -> None:
        """Read the job and record what changed; NotFoundError if there is no such job."""
        job = await asyncio.to_thread(self.store.read_job, job_id)
        self.feeds[job_id].record_changes(job)

    async def follow(
        self, job_id: str, last_event_id: str | None
    ) -> AsyncIterator[tuple[str, JobEvent]]:
        """Events with their ids, until the job's folder is deleted. Call refresh first."""
        while True:
            for event_id, event in self.feeds[job_id].events_after(last_event_id):
                last_event_id = event_id
                yield event_id, event
            await asyncio.sleep(SECONDS_BETWEEN_READS)
            try:
                await self.refresh(job_id)
            except NotFoundError:
                return
