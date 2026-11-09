"""Scripted disposable Chatter attempts and a durable single-host queue."""

import argparse
import asyncio
import json
import signal
from pathlib import Path

from chatter_rollout.attempt import run_attempt
from chatter_rollout.export import export_attempts
from chatter_rollout.queue import Queue
from chatter_rollout.recovery import recover_attempt
from chatter_rollout.supervisor import SupervisorLock, run_queue


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description=__doc__)
    result.add_argument("--root", type=Path, required=True)
    sub = result.add_subparsers(dest="command", required=True)
    attempt = sub.add_parser("attempt")
    attempt.add_argument("--postgres-image", required=True)
    attempt.add_argument("--frontend", required=True, type=Path)
    attempt.add_argument("--mode", choices=["visual", "browser_code"], default="visual")
    attempt.add_argument("--code-image")
    submit = sub.add_parser("submit")
    submit.add_argument("config", type=Path)
    run = sub.add_parser("run")
    run.add_argument("--slots", type=int, default=1)
    status = sub.add_parser("status")
    status.add_argument("--job")
    cancel = sub.add_parser("cancel")
    cancel.add_argument("attempt_id")
    retry = sub.add_parser("retry")
    retry.add_argument("attempt_id")
    reconcile = sub.add_parser("reconcile")
    reconcile.add_argument("attempt_id")
    export = sub.add_parser("export")
    export.add_argument("--job")
    export.add_argument("--metadata", type=Path, required=True)
    export.add_argument("--archive", type=Path, required=True)
    return result


async def main() -> int:
    args = parser().parse_args()
    if args.command == "attempt":
        task = asyncio.current_task()
        assert task is not None
        asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, task.cancel)
        result = await run_attempt(
            args.root,
            postgres_image=args.postgres_image,
            frontend=args.frontend,
            mode=args.mode,
            code_image=args.code_image,
        )
        print(json.dumps(result))
        return (
            0
            if (
                result["primary"]["outcome"] == "completed"
                and result["grade"] is True
                and result["cleanup"]["status"] == "complete"
                and not result.get("evidence_errors")
            )
            else 1
        )
    if args.command == "run":
        stop = asyncio.Event()
        loop = asyncio.get_running_loop()
        for signum in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(signum, stop.set)
        rows = await run_queue(args.root, args.slots, stop=stop)
        print(
            json.dumps(
                [
                    {key: value for key, value in row.items() if key != "token"}
                    for row in rows
                ]
            )
        )
        return int(
            any(
                row["status"] not in {"succeeded", "cancelled", "interrupted"}
                for row in rows
            )
        )
    queue = Queue(args.root)
    if args.command == "submit":
        print(json.dumps({"job_id": queue.submit(json.loads(args.config.read_text()))}))
    elif args.command == "status":
        print(
            json.dumps(
                [
                    {key: value for key, value in row.items() if key != "token"}
                    for row in queue.rows(args.job)
                ]
            )
        )
    elif args.command == "cancel":
        print(json.dumps({"requested": queue.request_cancel(args.attempt_id)}))
    elif args.command == "retry":
        print(json.dumps({"attempt_id": queue.retry(args.attempt_id)}))
    elif args.command == "reconcile":
        lock = SupervisorLock(queue.root)
        try:
            row = next(item for item in queue.rows() if item["id"] == args.attempt_id)
            if row["status"] != "needs_attention":
                raise ValueError("Only unresolved attempts need reconciliation")
            result = await recover_attempt(queue.root, row)
            print(
                json.dumps(
                    {
                        "reconciled": queue.reconcile(row["id"], row["token"], result),
                        "result": result,
                    }
                )
            )
        finally:
            lock.close()
    else:
        print(
            json.dumps(
                export_attempts(
                    args.root, queue.rows(args.job), args.metadata, args.archive
                )
            )
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
