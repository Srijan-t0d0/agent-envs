"""Explicit opt-in paid visual runner; the existing MCP CLI remains unchanged."""

import argparse
import asyncio
import json
import os
import signal
from pathlib import Path

import httpx

from harness.evidence import sanitize
from harness.openai import OpenAIProvider
from harness.openrouter import OpenRouterProvider


# Require explicit target, model, artifact location, and cost approval.
def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(
        prog="python -m harness.visual_cli",
        description="Run a paid visual browser episode against an approved disposable loopback instance.",
    )
    result.add_argument("task", type=Path, help="file containing the task instruction")
    result.add_argument(
        "--approved-url",
        required=True,
        help="explicitly approved disposable synthetic loopback instance",
    )
    result.add_argument(
        "--artifacts", required=True, type=Path, help="fresh directory, must not exist"
    )
    result.add_argument(
        "--model",
        required=True,
        help="verified image+function-tool capable model",
    )
    result.add_argument(
        "--cost-approved",
        action="store_true",
        required=True,
        help="confirm capability/pricing check and user acceptance of estimated cost",
    )
    result.add_argument(
        "--provider", choices=("openrouter", "openai"), default="openrouter"
    )
    result.add_argument("--only", help="pin an OpenRouter provider with no fallback")
    result.add_argument(
        "--action-limit",
        type=int,
        default=30,
        help="maximum model decisions (default: %(default)s)",
    )
    result.add_argument(
        "--timeout",
        type=float,
        default=120,
        help="overall episode timeout in seconds (default: %(default)s)",
    )
    result.add_argument(
        "--provider-timeout",
        type=float,
        default=30,
        help="model request timeout in seconds (default: %(default)s)",
    )
    result.add_argument(
        "--operation-timeout",
        type=float,
        default=5,
        help="browser operation timeout in seconds (default: %(default)s)",
    )
    return result


# Configure the paid provider and run one visual attempt from a task file.
async def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    if args.provider == "openai" and args.only is not None:
        raise SystemExit("--only is supported only by OpenRouter")
    key_name = "OPENAI_API_KEY" if args.provider == "openai" else "OPENROUTER_API_KEY"
    key = os.environ.get(key_name)
    if key is None or key == "":
        raise SystemExit(f"{key_name} is not set")
    # Optional browser dependency stays off the existing MCP import path.
    from harness.visual import run_visual

    # Turn termination into cancellation so the runner can save evidence and clean up.
    task = asyncio.current_task()
    assert task is not None
    loop = asyncio.get_running_loop()
    loop.add_signal_handler(signal.SIGTERM, task.cancel)
    try:
        # Optionally pin provider routing without fallback, then pass through limits.
        async with httpx.AsyncClient(
            base_url="https://api.openai.com/v1"
            if args.provider == "openai"
            else "https://openrouter.ai/api/v1",
            headers={"Authorization": f"Bearer {key}"},
            timeout=args.provider_timeout,
        ) as http:
            provider = (
                OpenAIProvider if args.provider == "openai" else OpenRouterProvider
            )(
                http,
                args.model,
                routing={"only": [args.only], "allow_fallbacks": False}
                if args.only
                else None,
            )
            summary = await run_visual(
                provider,
                args.task.read_text(),
                args.approved_url,
                args.artifacts,
                action_limit=args.action_limit,
                timeout=args.timeout,
                provider_timeout=args.provider_timeout,
                operation_timeout=args.operation_timeout,
            )
    finally:
        loop.remove_signal_handler(signal.SIGTERM)
    print(json.dumps(sanitize(summary)))
    return 0 if summary["stop_reason"] in {"done", "decision_limit"} else 1


# Expose the async runner as a command-line entry point.
if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
