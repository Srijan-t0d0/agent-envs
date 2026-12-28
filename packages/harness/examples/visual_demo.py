"""Run a deterministic, synthetic visual attempt without a model or paid calls."""

import asyncio
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import override

from harness.provider import Message, ScriptedProvider
from harness.visual import run_visual

# A self-contained loopback form provides a predictable, disposable target.
PAGE = b"""<!doctype html>
<html lang="en"><meta charset="utf-8"><title>Synthetic input</title>
<style>body{font:20px sans-serif;margin:60px} input{font:20px sans-serif;width:320px;padding:12px}</style>
<h1>Synthetic input</h1><label for="entry">Enter a message, then press Enter</label><br>
<input id="entry" autocomplete="off"><p id="result">Waiting</p>
<script>
document.querySelector('input').addEventListener('keydown', event => {
  if (event.key === 'Enter') {
    const value = event.target.value;
    fetch('/submit', {method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({value})}).then(() => {
        document.querySelector('#result').textContent = 'Submitted: ' + value;
      });
  }
});
</script></html>"""


# Wrap each scripted action in the provider's assistant tool-call format.
def reply(index: int, action: Message) -> Message:
    return {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {
                "id": f"call-{index}",
                "type": "function",
                "function": {
                    "name": "computer_action",
                    "arguments": json.dumps(action),
                },
            }
        ],
    }


# Start a fixture, run the scripted attempt, and check its independent state.
def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("Usage: visual_demo.py OUTPUT_DIR (must not exist)")
    artifacts = Path(sys.argv[1])
    state: dict[str, list[str]] = {"submissions": []}
    lock = threading.Lock()

    # Serve the form and record only validated submissions under a shared lock.
    class Handler(BaseHTTPRequestHandler):
        # Return the same synthetic page for fixture requests.
        def do_GET(self) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(PAGE)

        # Accept only bounded JSON submissions to the fixture endpoint.
        def do_POST(self) -> None:
            if self.path != "/submit":
                self.send_error(404)
                return
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 4096:
                self.send_error(400)
                return
            try:
                value = json.loads(self.rfile.read(length))["value"]
                if not isinstance(value, str):
                    raise TypeError()
            except (ValueError, KeyError, TypeError):
                self.send_error(400)
                return
            with lock:
                state["submissions"].append(value)
            self.send_response(204)
            self.end_headers()

        # Suppress routine server logs so demo output stays focused on artifacts.
        @override
        def log_message(self, format: str, *args: object) -> None:
            pass

    # Bind an ephemeral loopback port and serve it on a disposable background thread.
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
    )
    thread.start()
    # Script the same input sequence a screenshot-only agent could perform.
    actions: list[Message] = [
        {"kind": "click", "x": 170, "y": 190},
        {"kind": "type", "text": "Hello synthetic world"},
        {"kind": "press", "key": "Enter"},
        {"kind": "done"},
    ]
    try:
        summary = asyncio.run(
            run_visual(
                ScriptedProvider(
                    [reply(i, action) for i, action in enumerate(actions, 1)]
                ),
                "Enter Hello synthetic world and submit it.",
                f"http://127.0.0.1:{server.server_port}/",
                artifacts,
            )
        )
        # Independently observe the fixture, rather than inferring success from done.
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            with lock:
                if state["submissions"]:
                    break
            time.sleep(0.02)
        with lock:
            snapshot = {"submissions": list(state["submissions"])}
        (artifacts / "fixture-state.json").write_text(
            json.dumps(snapshot, indent=2) + "\n"
        )
        if summary["stop_reason"] != "done" or snapshot["submissions"] != [
            "Hello synthetic world"
        ]:
            raise SystemExit("Demo failed; inspect summary.json and fixture-state.json")
        print(f"Synthetic attempt saved to {artifacts}")
    finally:
        # shutdown waits for serve_forever; never let fixture teardown hang the process.
        stopper = threading.Thread(target=server.shutdown, daemon=True)
        stopper.start()
        stopper.join(timeout=2)
        server.server_close()
        thread.join(timeout=2)


# Run only when invoked directly.
if __name__ == "__main__":
    main()
