"""Run a disposable local workspace: uv run --package chatter python -m chatter.dev."""

import json
import signal
from importlib.resources import files
from types import FrameType

import uvicorn

from chatter.ui import create_ui_app
from chatter.world import drop_world, fresh_world


def configured_port(name: str) -> int:
    config = json.loads(files("chatter").joinpath("dev_config.json").read_text())
    port = config[name]
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError(f"Invalid {name} in chatter/dev_config.json")
    return port


def _exit_on_sigterm(signum: int, frame: FrameType | None) -> None:
    raise SystemExit(128 + signum)


def main() -> None:
    previous = signal.signal(signal.SIGTERM, _exit_on_sigterm)
    try:
        url = fresh_world()
        try:
            uvicorn.run(
                create_ui_app(url),
                host="127.0.0.1",
                port=configured_port("backend_port"),
            )
        finally:
            drop_world(url)
    finally:
        signal.signal(signal.SIGTERM, previous)


if __name__ == "__main__":
    main()
