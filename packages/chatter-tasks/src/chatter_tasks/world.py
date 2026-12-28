"""One task's Chatter world, run as the `app` service of a Harbor task.

serve   creates the seeded world, saves it as baseline.json and serves the app.
finish  is Harbor's collect hook, run once the agent has ended. It stops the app and
        waits for final-state.json, so nothing can still write when the state is saved.

If the app crashes, its container stops, finish cannot run and there is no final
state. The grader then gives no reward, rather than blaming the agent with a 0.
"""

import argparse
import json
import os
import re
import signal
import socket
import sys
import time
from pathlib import Path
from typing import Any

import uvicorn
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import NullPool

from chatter.world import add_world_messages, fresh_world
from chatter_tasks.app import create_app
from chatter_tasks.scenario import SCENARIOS, SETUPS, snapshot

EVIDENCE = Path("/evidence")
FRONTEND = Path("/frontend")
PORT = 8080
TOOLS = ("mcp-server", 8000)
ACTOR_TOKEN = "xoxp-ana"  # seeded, and worth nothing outside this world
# Docker picks the published port on the host, so any port is accepted there.
KNOWN_HOST = re.compile(rf"127\.0\.0\.1:\d+|app:{PORT}")


def save(name: str, value: Any) -> None:
    """Write whole or not at all: a half-written state must not be graded."""
    part = EVIDENCE / f"{name}.part"
    part.write_text(json.dumps(value))
    part.replace(EVIDENCE / name)


def wait_for_database(seconds: float = 60) -> None:
    engine = create_engine(
        os.environ["CHATTER_ADMIN_URL"].replace("postgresql:", "postgresql+psycopg:"),
        poolclass=NullPool,
    )
    deadline = time.monotonic() + seconds
    while True:
        try:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
            return
        except OperationalError:
            if time.monotonic() > deadline:
                raise
            time.sleep(0.2)


def serve(scenario: str) -> None:
    task = SCENARIOS[scenario]
    EVIDENCE.mkdir(exist_ok=True)
    wait_for_database()
    url = fresh_world()
    if task.setup is not None:
        add_world_messages(url, SETUPS[task.setup])
    # The grader compares against the world the agent saw, setup included.
    save("baseline.json", {**snapshot(url), "setup": task.setup})

    app = create_app(
        url, FRONTEND, ACTOR_TOKEN, lambda host: bool(KNOWN_HOST.fullmatch(host))
    )
    server = uvicorn.Server(
        uvicorn.Config(
            app,
            host="0.0.0.0",
            port=PORT,
            timeout_graceful_shutdown=5,
            access_log=False,
        )
    )
    finishing = False

    def stop_serving(*_: object) -> None:
        nonlocal finishing
        finishing = True
        server.should_exit = True

    signal.signal(signal.SIGUSR1, stop_serving)
    server.run()
    if not finishing:
        sys.exit("the app stopped before the trial was finished")
    save("final-state.json", snapshot(url))
    # Stay up, so that Harbor can copy the evidence out, until Docker stops us.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    while True:
        signal.pause()


def finish(*, has_tools: bool, seconds: float = 40) -> None:
    if has_tools:
        try:
            socket.create_connection(TOOLS, timeout=2).close()
        except OSError:
            save("crashed.json", TOOLS[0])
    os.kill(1, signal.SIGUSR1)
    deadline = time.monotonic() + seconds
    while not (EVIDENCE / "final-state.json").exists():
        if time.monotonic() > deadline:
            sys.exit("the final state was not saved in time")
        time.sleep(0.1)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    serving = actions.add_parser("serve", help="create the world and serve the app")
    serving.add_argument("scenario", choices=sorted(SCENARIOS))
    finishing = actions.add_parser(
        "finish", help="stop the app and save the final state"
    )
    finishing.add_argument(
        "--no-tools", action="store_true", help="the task has no MCP server"
    )
    args = parser.parse_args()
    if args.action == "serve":
        serve(args.scenario)
    else:
        finish(has_tools=not args.no_tools)


if __name__ == "__main__":
    main()
