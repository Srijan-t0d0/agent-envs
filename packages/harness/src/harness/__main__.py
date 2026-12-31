"""Run one episode: python -m harness TASK_FILE --mcp-url URL --model MODEL --log PATH."""

import argparse
import asyncio
import json
import os
import sys
from contextlib import AbstractAsyncContextManager, nullcontext
from pathlib import Path

from mcp import Client

from harness.evidence import sanitize
from harness.model_client import open_provider, pinned
from harness.model_server import ModelServer, open_model_server
from harness.openrouter import OpenRouterProvider, ProviderError
from harness.provider import ScriptedProvider, load_script
from harness.tools_agent import run_episode


async def main() -> int:
    # This remains the MCP entry point; browser modes have their own explicit CLI modules.
    parser = argparse.ArgumentParser(
        prog="python -m harness",
        description="Run one agent episode using an MCP tool server and a model.",
    )
    parser.add_argument("task", type=Path, help="a file holding the task instruction")
    parser.add_argument(
        "--mcp-url",
        default="http://localhost:18019/mcp",
        help="MCP tool server URL (default: %(default)s)",
    )
    parser.add_argument(
        "--model",
        default="deepseek/deepseek-v4.1-flash",
        help="OpenRouter model ID (default: %(default)s)",
    )
    parser.add_argument(
        "--model-url",
        help="ask --model on this OpenAI-compatible server, such as http://HOST:8000/v1",
    )
    parser.add_argument(
        "--record-tokens",
        action="store_true",
        help="log token IDs and log-probabilities; needs --model-url",
    )
    parser.add_argument(
        "--log",
        type=Path,
        default=Path("runs/episode.jsonl"),
        help="episode JSONL log path (default: %(default)s)",
    )
    parser.add_argument("--summary", type=Path, help="write episode totals as JSON")
    parser.add_argument(
        "--max-turns",
        type=int,
        default=20,
        help="maximum model turns (default: %(default)s)",
    )
    parser.add_argument(
        "--sort",
        choices=["price", "throughput", "latency"],
        help="OpenRouter provider sorting preference",
    )
    parser.add_argument(
        "--only", help="pin one host, e.g. open-inference; no fallbacks"
    )
    parser.add_argument(
        "--script", type=Path, help="replay these JSON turns; no model is called"
    )
    args = parser.parse_args()

    # Prepare host-side logging and credentials before opening either network client.
    args.log.parent.mkdir(parents=True, exist_ok=True)
    key = os.environ.get("OPENROUTER_API_KEY", "")
    if not key and args.script is None and args.model_url is None:
        raise SystemExit(
            "OPENROUTER_API_KEY is not set (try: uv run --env-file .env ...)"
        )
    # Explicit host pinning disables fallbacks; sorting only influences provider selection.
    routing = pinned(args.only) or ({"sort": args.sort} if args.sort else None)
    if routing and args.model_url is not None:
        raise SystemExit("--only and --sort are for OpenRouter, not for --model-url")
    if args.record_tokens and args.model_url is None:
        raise SystemExit("--record-tokens needs --model-url")
    model: AbstractAsyncContextManager[ScriptedProvider | OpenRouterProvider]
    if args.script is not None:
        model = nullcontext(ScriptedProvider(load_script(args.script)))
    elif args.model_url is not None:
        server = ModelServer(
            url=args.model_url, model=args.model, record_tokens=args.record_tokens
        )
        model = open_model_server(server, timeout=120)
    else:
        model = open_provider(args.model, key, routing=routing, timeout=120)
    # Both client connections are scoped to the episode and close on failure as well as success.
    async with (
        model as provider,
        Client(args.mcp_url) as client,
    ):
        episode = None
        problem = None
        try:  # catch it inside: anything raised out of Client comes out wrapped
            # Read the task and delegate the bounded MCP conversation to the existing loop.
            episode = await run_episode(
                provider,
                client,
                args.task.read_text(),
                log_path=args.log,
                max_turns=args.max_turns,
            )
        except ProviderError as error:
            problem = sanitize(str(error))
            print(f"model call failed: {problem}", file=sys.stderr)
            return 1
        finally:
            # Preserve the existing MCP summary convention, including when no episode completes.
            usage = [call["usage"] for call in provider.calls]
            summary = json.dumps(
                {
                    "stop": episode.stop if episode else "error",
                    "turns": episode.turns if episode else len(provider.calls),
                    "cost_usd": sum(u.get("cost", 0) for u in usage),
                    "input_tokens": sum(u.get("prompt_tokens", 0) for u in usage),
                    "cached_tokens": sum(
                        (u.get("prompt_tokens_details") or {}).get("cached_tokens", 0)
                        for u in usage
                    ),
                    "output_tokens": sum(u.get("completion_tokens", 0) for u in usage),
                    "providers": [call["provider"] for call in provider.calls],
                    "error": problem,
                    "failed_calls": provider.failed_calls,
                }
            )
            if args.summary:
                args.summary.parent.mkdir(parents=True, exist_ok=True)
                args.summary.write_text(summary + "\n")
            print(summary)
    assert episode is not None
    print(f"answer: {episode.answer}")
    return 0


# Turn the async command's return value into the process exit status.
raise SystemExit(asyncio.run(main()))
