"""Explicit browser-code CLI; owned fixture inside a local Docker Sandbox."""

import argparse
import asyncio
import json
import os
import signal
from pathlib import Path

import httpx

from harness.browser_code import FIXTURE, run_browser_code
from harness.evidence import sanitize
from harness.openai import OpenAIProvider
from harness.openrouter import OpenRouterProvider


# Restrict execution to the owned fixture and require explicit image and cost approval.
def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(
        prog="python -m harness.browser_code_cli",
        description="Run a paid browser-code episode against an owned fixture in a local Docker Sandbox.",
    )
    result.add_argument("task", type=Path, help="file containing the task instruction")
    result.add_argument(
        "--fixture",
        required=True,
        choices=[FIXTURE],
        help="owned synthetic fixture to run",
    )
    result.add_argument(
        "--image",
        required=True,
        help="immutable local worker image ID; loaded into a fresh sbx microVM",
    )
    result.add_argument(
        "--artifacts", required=True, type=Path, help="fresh output directory"
    )
    result.add_argument(
        "--model",
        required=True,
        help="verified image+tool model",
    )
    result.add_argument(
        "--cost-approved",
        required=True,
        action="store_true",
        help="operator confirms capability/price check and user-accepted estimate",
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
        "--execution-timeout",
        type=float,
        default=10,
        help="timeout per code execution in seconds (default: %(default)s)",
    )
    return result


# Keep the paid provider on the host; run browser code in a Docker Sandbox.
async def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    if args.provider == "openai" and args.only is not None:
        raise SystemExit("--only is supported only by OpenRouter")
    key_name = "OPENAI_API_KEY" if args.provider == "openai" else "OPENROUTER_API_KEY"
    key = os.environ.get(key_name)
    if key is None or key == "":
        raise SystemExit(f"{key_name} is not set")
    # Convert termination into cancellation so the runner can preserve evidence.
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
            summary = await run_browser_code(
                provider,
                args.task.read_text(),
                args.fixture,
                args.artifacts,
                image=args.image,
                action_limit=args.action_limit,
                timeout=args.timeout,
                provider_timeout=args.provider_timeout,
                execution_timeout=args.execution_timeout,
            )
    finally:
        loop.remove_signal_handler(signal.SIGTERM)
    print(json.dumps(sanitize(summary)))
    return 0 if summary["stop_reason"] in {"finish", "decision_limit"} else 1


# Expose the async runner as a command-line entry point.
if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
