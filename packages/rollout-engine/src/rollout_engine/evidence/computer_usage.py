"""How busy a computer is, and how busy this one is. Only this file uses psutil."""

import time
from dataclasses import dataclass

import psutil  # type: ignore[import-untyped]

# Over a shorter time the CPU's own counters are too coarse to give a rate.
SHORTEST_SECONDS = 1


@dataclass(frozen=True, kw_only=True)
class ComputerUsage:
    """What could not be read is None."""

    cpu_used_cores: float | None
    cpu_total_cores: float | None
    memory_used_bytes: int | None
    memory_total_bytes: int | None


class HostUsageReader:
    """Reads the computer that the engine runs on."""

    def __init__(self) -> None:
        self._start_measuring_cpu()

    def _start_measuring_cpu(self) -> float:
        """Return the percentage in use since this was last called."""
        self.measured_since = time.monotonic()
        return float(psutil.cpu_percent())

    def read(self) -> ComputerUsage:
        total_cores = psutil.cpu_count()
        used_cores = None
        if total_cores and time.monotonic() - self.measured_since >= SHORTEST_SECONDS:
            used_cores = self._start_measuring_cpu() / 100 * total_cores
        memory = psutil.virtual_memory()
        return ComputerUsage(
            cpu_used_cores=used_cores,
            cpu_total_cores=total_cores,
            memory_used_bytes=memory.total - memory.available,
            memory_total_bytes=memory.total,
        )
