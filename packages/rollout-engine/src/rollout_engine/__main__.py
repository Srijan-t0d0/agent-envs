"""Run Harbor task folders: one attempt at a time, or many through a durable queue."""

import argparse
import asyncio
import json
import signal
from pathlib import Path

from harness.model_server import ModelServer
from rollout_engine.attempt import AttemptOptions, run_attempt
from rollout_engine.evidence.store import open_evidence_store
from rollout_engine.export import export_attempts
from rollout_engine.queue import Queue
from rollout_engine.recovery import recover_attempt
from rollout_engine.settings import KINDS, AgentSettings, ClusterSettings, Prices
from rollout_engine.summary import summarize
from rollout_engine.supervisor import SupervisorLock, run_queue


def add_cluster_options(command: argparse.ArgumentParser) -> None:
    command.add_argument(
        "--cluster",
        metavar="CONTEXT",
        help="run in this Kubernetes cluster (default: Docker on this machine)",
    )
    command.add_argument("--registry", help="where the cluster gets its images")
    command.add_argument("--kubeconfig", help="the file that describes the cluster")
    command.add_argument(
        "--desktop-access",
        metavar="HOW",
        help="reach desktops through exec (the default) or forward, or directly from "
        "this machine's address range, such as 10.0.1.5/32",
    )


def read_cluster_options(args: argparse.Namespace) -> ClusterSettings | None:
    if args.cluster is None:
        if args.registry or args.kubeconfig or args.desktop_access:
            raise SystemExit(
                "--registry, --kubeconfig and --desktop-access need --cluster"
            )
        return None
    if args.registry is None:
        raise SystemExit("--cluster needs --registry")
    return ClusterSettings(
        context=args.cluster,
        registry=args.registry,
        kubeconfig=args.kubeconfig and str(Path(args.kubeconfig).resolve()),
        desktop_access=args.desktop_access or "exec",
    )


def add_price_options(command: argparse.ArgumentParser) -> None:
    command.add_argument(
        "--machine-usd-per-hour",
        type=float,
        metavar="USD",
        help="what one machine of the cluster costs, to save it with the results",
    )
    command.add_argument(
        "--cluster-usd-per-hour",
        type=float,
        metavar="USD",
        help="what the cluster itself costs, without its machines",
    )


def read_prices(args: argparse.Namespace) -> Prices | None:
    prices = (args.machine_usd_per_hour, args.cluster_usd_per_hour)
    if prices == (None, None):
        return None
    if None in prices or args.cluster is None:
        raise SystemExit("the two prices go together, and need --cluster")
    return Prices(machine_usd_per_hour=prices[0], cluster_usd_per_hour=prices[1])


def read_model_server(args: argparse.Namespace) -> ModelServer | None:
    if args.model_url is None:
        if args.record_tokens:
            raise SystemExit("--record-tokens needs --model-url")
        return None
    return ModelServer(
        url=args.model_url,
        model=args.model or "",
        record_tokens=args.record_tokens,
    )


def add_evidence_option(command: argparse.ArgumentParser) -> None:
    command.add_argument(
        "--evidence-bucket",
        metavar="BUCKET",
        help="also keep every attempt's files in this S3 bucket",
    )


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description=__doc__)
    result.add_argument(
        "--root",
        type=Path,
        required=True,
        help="directory for queue state and attempt artifacts",
    )
    sub = result.add_subparsers(dest="command", required=True)
    attempt = sub.add_parser(
        "attempt",
        help="run one attempt now",
        description="Run one agent on one task, without the queue.",
    )
    attempt.add_argument("task", type=Path, help="a task folder, such as tasks/NAME")
    attempt.add_argument(
        "--agent",
        choices=sorted(KINDS),
        default="solution",
        help="who does the task (default: the task's own solution)",
    )
    attempt.add_argument("--script", help="fixed replies, or a Python file for python")
    attempt.add_argument("--model", help="a paid model, instead of a script")
    attempt.add_argument(
        "--approve-cost", action="store_true", help="allow the model to cost money"
    )
    attempt.add_argument(
        "--model-url",
        help="ask --model on your own OpenAI-compatible server; needs no approval",
    )
    attempt.add_argument(
        "--record-tokens",
        action="store_true",
        help="save token IDs and log-probabilities; needs --model-url",
    )
    attempt.add_argument("--image", help="gateway image ID, for browser_code")
    add_cluster_options(attempt)
    add_evidence_option(attempt)
    submit = sub.add_parser(
        "submit",
        help="enqueue a job",
        description="Submit a JSON job configuration to the durable queue.",
    )
    submit.add_argument("config", type=Path, help="path to the JSON job configuration")
    run = sub.add_parser(
        "run",
        help="process queued attempts",
        description="Run the queue supervisor and process pending attempts.",
    )
    run.add_argument(
        "--max-running",
        type=int,
        default=1,
        help="attempts at once, up to 16 with Docker and 200 in a cluster "
        "(default: %(default)s)",
    )
    run.add_argument(
        "--max-stuck",
        type=int,
        default=0,
        help="attempts that may need attention before new work stops "
        "(default: %(default)s; less than --max-running)",
    )
    add_cluster_options(run)
    add_evidence_option(run)
    add_price_options(run)
    status = sub.add_parser(
        "status",
        help="show attempt status",
        description="Print queue attempt records as JSON.",
    )
    status.add_argument("--job", help="show only attempts for this job ID")
    status.add_argument(
        "--summary",
        action="store_true",
        help="count how the attempts of each task and agent ended",
    )
    cancel = sub.add_parser(
        "cancel",
        help="request attempt cancellation",
        description="Request cancellation of a queued or running attempt.",
    )
    cancel.add_argument("attempt_id", help="ID of the attempt to cancel")
    retry = sub.add_parser(
        "retry",
        help="enqueue an attempt retry",
        description="Create a new queued attempt from an existing attempt.",
    )
    retry.add_argument("attempt_id", help="ID of the attempt to retry")
    reconcile = sub.add_parser(
        "reconcile",
        help="recover an unresolved attempt",
        description="Recover and reconcile an attempt marked needs_attention.",
    )
    reconcile.add_argument("attempt_id", help="ID of the unresolved attempt to recover")
    export = sub.add_parser(
        "export",
        help="export attempt evidence",
        description="Export attempt metadata and an evidence archive.",
    )
    export.add_argument("--job", help="export only attempts for this job ID")
    export.add_argument(
        "--metadata", type=Path, required=True, help="output path for metadata JSONL"
    )
    export.add_argument(
        "--archive",
        type=Path,
        required=True,
        help="output path for the evidence archive",
    )
    return result


async def main() -> int:
    args = parser().parse_args()
    if args.command == "attempt":
        task = asyncio.current_task()
        assert task is not None
        asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, task.cancel)
        result = await run_attempt(
            AttemptOptions(
                root=args.root,
                task=args.task,
                agent=AgentSettings(
                    kind=args.agent,
                    script=args.script and str(Path(args.script).resolve()),
                    model=None if args.model_url else args.model,
                    model_server=read_model_server(args),
                    cost_approved=args.approve_cost,
                    image=args.image,
                ),
                cluster=read_cluster_options(args),
                evidence_store=open_evidence_store(args.evidence_bucket),
            )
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
        rows = await run_queue(
            args.root,
            args.max_running,
            max_stuck=args.max_stuck,
            stop=stop,
            cluster=read_cluster_options(args),
            evidence_store=open_evidence_store(args.evidence_bucket),
            prices=read_prices(args),
        )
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
    elif args.command == "status" and args.summary:
        print(json.dumps(summarize(queue.rows(args.job))))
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
