"""One exclusive local supervisor; SQLite transactions never span execution."""

import asyncio
import fcntl
import json
import os
import uuid
from pathlib import Path
from typing import Any

from chatter_rollout.attempt import run_attempt
from chatter_rollout.options import AttemptOptions
from chatter_rollout.queue import Queue
from chatter_rollout.recovery import recover_attempt

Message = dict[str, Any]


def interrupted_result(stopped: bool) -> Message:
    return {
        "primary": {"outcome": "interrupted"},
        "grade": None,
        "writes_stopped": stopped,
        "cleanup": {"status": "complete" if stopped else "failed", "errors": []},
    }


class SupervisorLock:
    def __init__(self, root: Path) -> None:
        root.mkdir(parents=True, exist_ok=True)
        self.fd = os.open(
            root / "supervisor.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600
        )
        try:
            fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(self.fd)
            raise RuntimeError(
                "This queue/runtime root already has a supervisor"
            ) from None

    def close(self) -> None:
        fcntl.flock(self.fd, fcntl.LOCK_UN)
        os.close(self.fd)


async def run_queue(
    root: Path, slots: int = 1, *, stop: asyncio.Event | None = None
) -> list[Message]:
    if type(slots) is not int or not 1 <= slots <= 16:
        raise ValueError("Execution slots must be between 1 and 16")
    root = root.resolve()
    lock = SupervisorLock(root)
    try:
        queue = Queue(root)
        if any(item["status"] == "needs_attention" for item in queue.rows()):
            raise RuntimeError("Unresolved resources require explicit reconciliation")
        for row in queue.running():
            result = await recover_attempt(root, row)
            queue.interrupt(row["id"], row["token"], result)
            if result["cleanup"]["status"] != "complete":
                raise RuntimeError(
                    "Recovery needs operator attention; no replacement work started"
                )
        owner = uuid.uuid4().hex
        active: dict[str, tuple[Message, asyncio.Task[Message]]] = {}
        attention = False

        async def execute(row: Message) -> Message:
            config = row["config"]
            try:
                return await run_attempt(
                    AttemptOptions(
                        root=root / "artifacts",
                        postgres_image=config["postgres_image"],
                        frontend=Path(config["frontend"]),
                        mode=row["mode"],
                        code_image=config.get("code_image"),
                        attempt_id=row["id"],
                        fault=config.get("fault", "none"),
                        execution_timeout=300 if row["mode"] == "browser_code" else 120,
                    )
                )
            except asyncio.CancelledError:
                path = root / "artifacts" / row["id"] / "attempt.json"
                if path.exists():
                    saved: Message = json.loads(path.read_text())
                    return saved
                return interrupted_result(True)
            except Exception as error:  # noqa: BLE001 - a worker failure must not lose its claim
                return {
                    "primary": {"outcome": "setup_error", "type": type(error).__name__},
                    "grade": None,
                    "writes_stopped": False,
                    "cleanup": {
                        "status": "failed",
                        "errors": [{"type": type(error).__name__}],
                    },
                }

        try:
            while True:
                stopping = attention or (stop is not None and stop.is_set())
                cancellations = {
                    row["id"] for row in queue.running() if row["cancel_requested"]
                }
                finished = [ident for ident, (_, task) in active.items() if task.done()]
                for ident in finished:
                    row, task = active.pop(ident)
                    try:
                        result = task.result()
                    except asyncio.CancelledError:
                        result = interrupted_result(True)
                    if stopping and ident not in cancellations:
                        queue.interrupt(ident, row["token"], result)
                    else:
                        queue.finish(ident, row["token"], result)
                # Use the committed status: cancellation can need attention even after cleanup.
                rows = queue.rows()
                attention = any(row["status"] == "needs_attention" for row in rows)
                stopping = attention or (stop is not None and stop.is_set())
                if not stopping:
                    while len(active) < slots:
                        claimed = queue.claim(owner)
                        if claimed is None:
                            break
                        active[claimed["id"]] = (
                            claimed,
                            asyncio.create_task(execute(claimed)),
                        )
                for ident, (_, task) in active.items():
                    if (
                        (stopping or ident in cancellations)
                        and not task.done()
                        and not task.cancelling()
                    ):
                        task.cancel()
                # No transaction remains open while deciding whether to finish the drain.
                if not active and (
                    stopping or not any(row["status"] == "queued" for row in rows)
                ):
                    break
                if active:
                    await asyncio.wait(
                        [task for _, task in active.values()],
                        timeout=0.05,
                        return_when=asyncio.FIRST_COMPLETED,
                    )
        finally:
            for _, task in active.values():
                task.cancel()
            for row, task in active.values():
                try:
                    result = await task
                except asyncio.CancelledError:
                    result = interrupted_result(False)
                queue.interrupt(row["id"], row["token"], result)
        return queue.rows()
    finally:
        lock.close()
