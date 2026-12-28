"""Owned scripted execution. Model-written Python runs only in the code container."""

import argparse
import asyncio
import json
import os
import signal
from pathlib import Path
from typing import override

from playwright.async_api import Page

from chatter_rollout.code_runtime import ChatterContainer
from chatter_rollout.scenario import ACTOR, CHANNEL, TEXT, VERSION
from harness.browser_code import run_browser_code
from harness.provider import Message, ScriptedProvider
from harness.visual import run_visual


def reply(number: int, name: str, arguments: Message) -> Message:
    return {
        "role": "assistant",
        "tool_calls": [
            {
                "id": str(number),
                "type": "function",
                "function": {
                    "name": name,
                    "arguments": json.dumps(arguments),
                },
            }
        ],
    }


class HeldProvider(ScriptedProvider):
    @override
    async def complete(self, messages: list[Message], tools: list[Message]) -> Message:
        Path(os.environ["CHATTER_ROLLOUT_READY"]).touch()
        await asyncio.Event().wait()
        raise AssertionError("Unreachable")


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--owner", required=True, help="attempt ownership marker for process tracking"
    )
    parser.add_argument(
        "--url", required=True, help="URL of the disposable Chatter instance"
    )
    parser.add_argument(
        "--artifacts",
        type=Path,
        required=True,
        help="output directory for execution evidence",
    )
    parser.add_argument(
        "--fault",
        choices=["none", "agent", "hold"],
        default="none",
        help="inject an agent failure or hold execution for recovery testing (default: %(default)s)",
    )
    parser.add_argument(
        "--mode",
        choices=["visual", "browser_code"],
        default="visual",
        help="browser interaction mode (default: %(default)s)",
    )
    parser.add_argument("--image", help="local worker image for browser_code mode")
    parser.add_argument(
        "--container-prefix", help="name prefix for owned browser-code containers"
    )
    parser.add_argument(
        "--postgres-host", help="PostgreSQL hostname to deny from the code container"
    )
    args = parser.parse_args()
    task = asyncio.current_task()
    assert task is not None
    asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, task.cancel)
    instruction = (
        f"As Ana, post exactly {TEXT!r} in #general once. Make no other changes."
    )
    if args.mode == "visual":
        actions: list[Message] = [
            {"kind": "click", "x": 650, "y": 625},
            {"kind": "type", "text": TEXT},
            {"kind": "press", "key": "Enter"},
            {"kind": "wait", "ms": 500},
            {"kind": "done"},
        ]
        responses = [
            reply(i, "computer_action", action) for i, action in enumerate(actions)
        ]
    else:
        responses = [
            reply(
                0,
                "execute_browser_code",
                {
                    "code": f"await page.get_by_role('textbox', name='Message #general', exact=True).fill({TEXT!r})\nawait observe()"
                },
            ),
            reply(
                1,
                "execute_browser_code",
                {
                    "code": f"await page.get_by_role('button', name='Send message', exact=True).click()\nawait page.get_by_text({TEXT!r}, exact=True).wait_for()\nawait observe()"
                },
            ),
            reply(2, "finish", {}),
        ]
    provider = ScriptedProvider(responses if args.fault != "agent" else [])
    if args.fault == "hold":
        provider = HeldProvider([])
    if args.mode == "browser_code":
        runtime = ChatterContainer(
            args.image,
            args.url,
            args.container_prefix,
            postgres_host=args.postgres_host,
            journal=args.artifacts.parent / "code-resources.json",
        )
        await run_browser_code(
            provider,
            instruction,
            runtime.target,
            args.artifacts,
            image=args.image,
            runtime=runtime,
            timeout=240,
            execution_timeout=15,
            task_identity={
                "scenario_version": VERSION,
                "seed": "chatter-canonical",
                "actor": ACTOR,
                "channel": CHANNEL,
            },
        )
    else:

        async def ready(page: Page) -> None:
            await page.get_by_role(
                "textbox", name="Message #general", exact=True
            ).wait_for()

        await run_visual(
            provider,
            instruction,
            args.url,
            args.artifacts,
            ready=ready,
            timeout=30,
            operation_timeout=10,
        )


if __name__ == "__main__":
    asyncio.run(main())
