"""Write the CPU time, memory and network use of an attempt's containers to resources.jsonl.

One small program per container prints a sample each second for as long as the agent
runs. Starting a new program for every sample would be costly in a cluster.
"""

import asyncio
import logging
import time
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass
from pathlib import Path

from rollout_engine.evidence.json_lines import append_record
from rollout_engine.evidence.repeated import repeated
from rollout_engine.processes import uninterrupted
from rollout_engine.world import TaskWorld

# Only sh, cat and sleep, because a database's image has no Python. A sample is printed
# in one piece: in a cluster, the later pieces would arrive up to a second late.
PRINT_SAMPLES = """
echo "pid $$"
cd /sys/fs/cgroup || exit 1
network=/proc/net/dev
[ -r $network ] || network=
while sample=$(cat cpu.stat memory.current memory.stat $network); do
  printf '%s\\nend\\n' "$sample"
  sleep 1
done
exit 1
"""
END_OF_SAMPLE = b"end\n"
CHECK_SECONDS = 0.2
LONGEST_WAIT_SECONDS = 2  # for a container that is slower than the others
SILENT_SECONDS = 10  # after this a container counts as gone
RESTART_SECONDS = 5
STOP_SECONDS = 5

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ContainerSample:
    cpu_seconds: float  # since the container started
    memory_bytes: int


@dataclass(frozen=True)
class NetworkCounters:
    """Since the container started, without what stayed inside it."""

    received_bytes: int
    sent_bytes: int


def parse_network(text: str) -> NetworkCounters | None:
    """Reads the lines of /proc/net/dev; None if there are none."""
    cards = {}
    for line in text.splitlines():
        name, colon, counters = line.partition(":")
        if colon:
            cards[name.strip()] = [int(counter) for counter in counters.split()]
    if not cards:
        return None
    cards.pop("lo", None)
    return NetworkCounters(
        received_bytes=sum(counters[0] for counters in cards.values()),
        sent_bytes=sum(counters[8] for counters in cards.values()),
    )


def parse_sample(text: str) -> ContainerSample:
    pairs = (line.split() for line in text.splitlines())
    values = {pair[0]: pair[1] for pair in pairs if len(pair) == 2}
    (memory_in_use,) = (line for line in text.splitlines() if line.isdecimal())
    return ContainerSample(
        cpu_seconds=int(values["usage_usec"]) / 1e6,
        # Like "docker stats": file cache the kernel can drop is not counted.
        memory_bytes=int(memory_in_use) - int(values["inactive_file"]),
    )


class ContainerSampler:
    """Reads one container's samples from the program that prints them."""

    def __init__(self, world: TaskWorld, service: str) -> None:
        self.world = world
        self.service = service
        self.latest: ContainerSample | None = None
        self.latest_network: NetworkCounters | None = None
        self.is_recorded = True  # there is nothing new to record yet
        self.last_heard_at = time.monotonic()
        self._is_stopping = False
        self._pid: str | None = None
        self._unread = b""

    @property
    def is_silent(self) -> bool:
        return time.monotonic() - self.last_heard_at > SILENT_SECONDS

    async def read_until_stopped(self) -> None:
        """Start the program again if it ends, as when the connection to it is lost."""
        while True:
            self._pid, self._unread = None, b""
            try:
                await self.world.stream_inside(
                    self.service, "sh", "-c", PRINT_SAMPLES, write=self._receive
                )
                reason = "its program ended"
            except Exception as error:  # noqa: BLE001 - a missing sample is no failure
                reason = type(error).__name__
            if self._is_stopping:
                return
            logger.warning("No samples from %s: %s", self.service, reason)
            await asyncio.sleep(RESTART_SECONDS)

    def _receive(self, data: bytes) -> None:
        *samples, self._unread = (self._unread + data).split(END_OF_SAMPLE)
        for sample in samples:
            text = sample.decode(errors="replace")
            if text.startswith("pid "):
                first_line, _, text = text.partition("\n")
                self._pid = first_line.removeprefix("pid ")
            try:
                self.latest = parse_sample(text)
            except (KeyError, ValueError):
                continue
            try:
                self.latest_network = parse_network(text)
            except (IndexError, ValueError):
                self.latest_network = None
            self.last_heard_at = time.monotonic()
            self.is_recorded = False

    async def stop_program(self) -> None:
        """Closing the connection is not enough: the program would go on without it."""
        self._is_stopping = True
        if self._pid is None:
            return
        async with asyncio.timeout(STOP_SECONDS):
            await self.world.stream_inside(
                *(self.service, "sh", "-c", f"kill {int(self._pid)}"),
                write=lambda data: None,
            )


class ResourceRecorder:
    """Puts the newest sample of every container on one line."""

    def __init__(self, samplers: list[ContainerSampler], path: Path) -> None:
        self.samplers = samplers
        self.path = path
        self.last_line_at = time.monotonic()

    async def record_new_samples(self) -> None:
        """Wait for all containers, or the graph would dip whenever one is late."""
        expected = [sampler for sampler in self.samplers if not sampler.is_silent]
        waiting_for = [sampler for sampler in expected if sampler.is_recorded]
        waited_seconds = time.monotonic() - self.last_line_at
        if len(waiting_for) == len(expected) or (
            waiting_for and waited_seconds < LONGEST_WAIT_SECONDS
        ):
            return
        containers, network = {}, {}
        for sampler in expected:
            sampler.is_recorded = True
            if sampler.latest is not None:
                containers[sampler.service] = asdict(sampler.latest)
            if sampler.latest_network is not None:
                network[sampler.service] = asdict(sampler.latest_network)
        append_record(self.path, containers=containers, network=network)
        self.last_line_at = time.monotonic()


@asynccontextmanager
async def resources_recorded(world: TaskWorld, path: Path) -> AsyncGenerator[None]:
    """Record while the block runs. Afterwards nothing of ours is left in the world."""
    try:
        services = await world.list_services()
    except Exception as error:  # noqa: BLE001 - an attempt without a graph still counts
        logger.warning("No samples at all: %s", type(error).__name__)
        services = []
    samplers = [ContainerSampler(world, service) for service in services]
    recorder = ResourceRecorder(samplers, path)
    reading = [
        asyncio.create_task(sampler.read_until_stopped()) for sampler in samplers
    ]
    try:
        async with repeated(
            "sampling", recorder.record_new_samples, wait_seconds=CHECK_SECONDS
        ):
            yield
    finally:
        _, cancelled = await uninterrupted(_stop(samplers, reading))
        if cancelled:
            raise asyncio.CancelledError


async def _stop(
    samplers: list[ContainerSampler], reading: list[asyncio.Task[None]]
) -> None:
    # A container that is gone has no program left to stop.
    await asyncio.gather(
        *(sampler.stop_program() for sampler in samplers), return_exceptions=True
    )
    for task in reading:
        task.cancel()
    await asyncio.gather(*reading, return_exceptions=True)
