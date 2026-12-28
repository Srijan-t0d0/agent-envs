"""Copy the agent's log out of its container while the agent is still writing it."""

from contextlib import AbstractAsyncContextManager
from pathlib import Path

from rollout_engine.evidence.repeated import repeated
from rollout_engine.task import MAIN
from rollout_engine.world import TaskWorld

COPY_SECONDS = 3


def log_kept_copied(
    world: TaskWorld, source: str, target: Path
) -> AbstractAsyncContextManager[None]:
    """If the container dies, the turns up to the last copy are still here."""
    unfinished = target.with_suffix(".tmp")

    async def copy_log() -> None:
        await world.copy_out(MAIN, source, unfinished)
        unfinished.replace(target)  # so that a reader never sees half a file

    return repeated("copying the agent's log", copy_log, wait_seconds=COPY_SECONDS)
