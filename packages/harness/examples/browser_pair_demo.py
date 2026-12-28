"""Compare plumbing on equivalent fresh fixtures, not model ability."""

import argparse
import asyncio
import importlib.util
import json
import threading
from collections.abc import Callable
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import cast

from harness.browser_code import run_browser_code
from harness.evidence import reconstruct_input
from harness.provider import Message, ScriptedProvider
from harness.visual import run_visual

TASK = "Enter Hello synthetic world and submit it."
IDENTITY: Message = {
    "task_id": "synthetic-submit-v1",
    "seed": "synthetic-form-v1",
    "acting_identity": "anonymous-synthetic",
}


# Wrap a scripted tool invocation in the provider's assistant-message format.
def call(ident: int, name: str, arguments: Message) -> Message:
    return {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {
                "id": f"call-{ident}",
                "type": "function",
                "function": {"name": name, "arguments": json.dumps(arguments)},
            }
        ],
    }


# Load the owned fixture factory to give the visual run its own fresh state.
def fixture_server(state: Path) -> ThreadingHTTPServer:
    # This is the trusted fixture module, never a source/path supplied by a worker.
    source = Path(__file__).resolve().parents[1] / "browser_worker" / "fixture.py"
    spec = importlib.util.spec_from_file_location("synthetic_fixture", source)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    factory = cast(Callable[[Path], ThreadingHTTPServer], module.FixtureServer)
    return factory(state)


# Compare both scripted modes on separate fixtures and verify their saved histories.
async def main(artifacts: Path, image: str) -> None:
    artifacts.mkdir(parents=True, exist_ok=False, mode=0o700)
    state_dir = artifacts / "visual-fixture"
    server = fixture_server(state_dir)
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
    )
    thread.start()
    # Exercise the visual mode through bounded viewport input on the host fixture.
    visual_provider = ScriptedProvider(
        [
            call(1, "computer_action", {"kind": "click", "x": 200, "y": 205}),
            call(
                2, "computer_action", {"kind": "type", "text": "Hello synthetic world"}
            ),
            call(3, "computer_action", {"kind": "press", "key": "Enter"}),
            call(4, "computer_action", {"kind": "done"}),
        ]
    )
    try:
        visual = await run_visual(
            visual_provider,
            TASK,
            f"http://127.0.0.1:{server.server_port}/",
            artifacts / "visual",
        )
        visual_state = json.loads((state_dir / "state.json").read_text())
    finally:
        await asyncio.to_thread(server.shutdown)
        server.server_close()
        thread.join(timeout=2)
    # Exercise browser-code mode against its separate container-local fixture.
    code_provider = ScriptedProvider(
        [
            call(
                1,
                "execute_browser_code",
                {
                    "code": "message = 'Hello synthetic world'\nawait page.get_by_label('Message', exact=True).fill(message)\nprint(await page.title())\nawait observe()"
                },
            ),
            call(
                2,
                "execute_browser_code",
                {
                    "code": "await page.get_by_role('button', name='Submit', exact=True).click()\nawait page.get_by_role('listitem').filter(has_text=message).wait_for()\nawait observe()"
                },
            ),
            call(3, "finish", {}),
        ]
    )
    code = await run_browser_code(
        code_provider,
        TASK,
        "synthetic-form",
        artifacts / "browser-code",
        image=image,
        task_identity=IDENTITY,
    )
    code_state_path = artifacts / "browser-code" / "trusted-fixture-state.json"
    code_state = (
        json.loads(code_state_path.read_text()) if code_state_path.exists() else None
    )
    # Compare independently recorded fixture state, not the agents' finish claims.
    expected = {"submissions": ["Hello synthetic world"]}
    checks = {
        "visual": visual_state == expected,
        "browser_code": code_state == expected,
    }
    # Inspect the exact scripted blocks: only UI locators, title and observe are used.
    pair = {
        "comparison": "scripted_plumbing_only",
        "task": TASK,
        "identity": IDENTITY,
        "grade": None,
        "independent_final_state_checks": checks,
        "trusted_ui_protocol_review": {
            "visual": "visual_tool_contract",
            "browser_code": "reviewed_ui_only_script",
        },
        "modes": {
            "visual": {
                "stop_reason": visual["stop_reason"],
                "decisions": visual["decisions"],
                "model": visual["model"],
                "browser": visual["browser"],
                "platform": visual["browser_platform"],
            },
            "browser_code": {
                "stop_reason": code["stop_reason"],
                "decisions": code["decisions"],
                "code_executions": code["code_executions"],
                "browser_operations": code["browser_operations"],
                "model": code["model"],
                "browser": code["trusted_browser"]["browser"]
                if "trusted_browser" in code
                else None,
                "execution_image": image,
            },
        },
        "limits": "Separate fresh fixture processes and storage; host versus container browser platform differs. No model benchmark.",
    }
    (artifacts / "pair-summary.json").write_text(json.dumps(pair, indent=2) + "\n")
    # Confirm evidence reconstruction reproduces every input the scripted provider saw.
    for index, history in enumerate(code_provider.seen, 1):
        reconstructed, _ = reconstruct_input(artifacts / "browser-code", index)
        assert reconstructed == history
    if not all(checks.values()) or code["stop_reason"] != "finish":
        raise SystemExit(
            "Pair demo failed; inspect evidence (never infer a grade from finish)"
        )
    print(json.dumps(pair, indent=2))


# Require a local worker image when invoked as a standalone comparison.
if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Compare scripted visual and browser-code runs on separate fresh fixtures."
    )
    parser.add_argument(
        "artifacts",
        type=Path,
        help="output directory for both runs and their comparison summary",
    )
    parser.add_argument(
        "--image", required=True, help="local worker image for the browser-code run"
    )
    args = parser.parse_args()
    asyncio.run(main(args.artifacts, args.image))
