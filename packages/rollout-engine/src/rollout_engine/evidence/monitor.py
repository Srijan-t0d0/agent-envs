"""Save how busy the machines are, and what the cluster warns of, while the engine runs.

A cluster forgets its warnings and may itself be gone tomorrow, so they are written
down here. This is for all attempts together: resources.py measures a single one.
"""

import asyncio
import logging
from collections.abc import AsyncGenerator, Awaitable
from contextlib import AbstractAsyncContextManager, asynccontextmanager, nullcontext
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from harness.evidence import save
from rollout_engine.cluster_state import ClusterStateReader, ClusterWarning, Machine
from rollout_engine.evidence.computer_usage import ComputerUsage, HostUsageReader
from rollout_engine.evidence.json_lines import append_record
from rollout_engine.evidence.repeated import repeated
from rollout_engine.evidence.store import EvidenceStore
from rollout_engine.settings import Prices

SAMPLE_SECONDS = 5
# The files hold the whole run, and each upload sends all of a file again.
UPLOAD_SECONDS = 30
# A cluster that does not answer must not hold up an engine that is stopping.
LONGEST_READ_SECONDS = 8

logger = logging.getLogger(__name__)


class Monitor:
    def __init__(self, folder: Path, cluster: ClusterStateReader | None) -> None:
        self.folder = folder
        self.cluster = cluster
        self.host = HostUsageReader()
        self.recorded_counts: dict[str, int] = {}  # by the warning's event ID
        self.last_failures: dict[str, str] = {}  # by what could not be read

    async def record(self) -> None:
        await asyncio.gather(self._record_sample(), self._record_new_warnings())

    async def _record_sample(self) -> None:
        machines: list[Machine] | None = []
        pods = None
        if self.cluster is not None:
            machines, pods = await asyncio.gather(
                self._read_or_none("machines", self.cluster.read_machines()),
                self._read_or_none("pods", self.cluster.count_pods()),
            )
        host = await self._read_or_none("engine host", self._read_host())
        append_record(
            self.folder / "samples.jsonl",
            machines=None if machines is None else [asdict(m) for m in machines],
            pods=pods and asdict(pods),
            engine_host=host and asdict(host),
        )

    async def _read_host(self) -> ComputerUsage:
        return self.host.read()

    async def _record_new_warnings(self) -> None:
        if self.cluster is None:
            return
        warnings = await self._read_or_none("warnings", self.cluster.list_warnings())
        for warning in warnings or []:
            if self.recorded_counts.get(warning.event_id) != warning.count:
                self._record_warning(warning)
                self.recorded_counts[warning.event_id] = warning.count

    def _record_warning(self, warning: ClusterWarning) -> None:
        append_record(
            self.folder / "warnings.jsonl",
            at=(warning.last_seen_at or datetime.now(UTC)).isoformat(),
            attempt_id=warning.attempt_id,
            object=warning.object,
            reason=warning.reason,
            message=warning.message,
            count=warning.count,
        )

    async def _read_or_none[T](self, part: str, reading: Awaitable[T]) -> T | None:
        """Each part fails alone. A failure that goes on is logged only once."""
        try:
            async with asyncio.timeout(LONGEST_READ_SECONDS):
                value = await reading
        except Exception as error:  # noqa: BLE001 - a missing measurement is no failure
            failure = type(error).__name__
            if self.last_failures.get(part) != failure:
                logger.warning("The monitor cannot read the %s: %s", part, failure)
            self.last_failures[part] = failure
            return None
        self.last_failures.pop(part, None)
        return value


@asynccontextmanager
async def monitored(
    root: Path,
    cluster: ClusterStateReader | None,
    prices: Prices | None,
    evidence_store: EvidenceStore | None,
) -> AsyncGenerator[None]:
    """Fill the engine root's monitor/ folder while the block runs."""
    folder = root / "monitor"
    try:
        folder.mkdir(exist_ok=True)
        if prices is not None:
            save(folder / "prices.json", asdict(prices))
    except OSError as error:  # attempts matter more than their measurements
        logger.warning("The monitor cannot write: %s", type(error).__name__)
    monitor = Monitor(folder, cluster)
    # The upload is the outer one, so the last sample is in the last upload.
    async with (
        _kept_uploaded(root, folder, evidence_store),
        repeated("monitoring", monitor.record, wait_seconds=SAMPLE_SECONDS),
    ):
        yield


def _kept_uploaded(
    root: Path, folder: Path, store: EvidenceStore | None
) -> AbstractAsyncContextManager[None]:
    if store is None:
        return nullcontext()
    # Many engine roots share a bucket, and their names can be the same.
    run_name = f"{root.name}-{datetime.now(UTC):%Y%m%dT%H%M%SZ}"
    return repeated(
        "uploading the monitor's files",
        lambda: store.save_monitor(run_name, folder),
        wait_seconds=UPLOAD_SECONDS,
    )
