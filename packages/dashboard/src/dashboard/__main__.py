"""Serve the dashboard on this machine: dashboard JOBS_DIR... [--engine ROOT]"""

import argparse
import subprocess
from pathlib import Path

import uvicorn

from dashboard.app import create_app
from dashboard.attempt_store import AttemptStore
from dashboard.engine_queue import CommandLineQueue
from dashboard.job_store import JobStore

HOST = "127.0.0.1"
REPOSITORY = Path(__file__).resolve().parents[4]
WEB_PROJECT = REPOSITORY / "apps" / "dashboard-web"


def existing_folder(argument: str) -> Path:
    path = Path(argument)
    if not path.is_dir():
        raise argparse.ArgumentTypeError(f"not a folder: {argument}")
    return path


def build_web_page() -> None:
    if not (WEB_PROJECT / "node_modules").is_dir():
        subprocess.run(["npm", "ci"], cwd=WEB_PROJECT, check=True)
    subprocess.run(["npm", "run", "build"], cwd=WEB_PROJECT, check=True)


def open_attempt_store(root: Path) -> AttemptStore:
    return AttemptStore(root, CommandLineQueue(root, REPOSITORY))


def main() -> None:
    parser = argparse.ArgumentParser(prog="dashboard", description=__doc__)
    parser.add_argument(
        "jobs_folders",
        metavar="JOBS_DIR",
        nargs="+",
        type=existing_folder,
        help="folder that holds Harbor job folders",
    )
    parser.add_argument(
        "--evidence",
        metavar="DIR",
        dest="attempts_folders",
        action="append",
        default=[],
        type=existing_folder,
        help="folder of desktop attempts, for their screenshots (repeatable)",
    )
    parser.add_argument(
        "--engine",
        metavar="ROOT",
        dest="engine_root",
        type=existing_folder,
        help="the rollout engine's --root folder, to show its queue",
    )
    parser.add_argument("--port", type=int, default=8090)
    parser.add_argument("--build", action="store_true", help="rebuild the web page")
    arguments = parser.parse_args()
    if arguments.build or not (WEB_PROJECT / "dist" / "index.html").is_file():
        build_web_page()
    app = create_app(
        JobStore(arguments.jobs_folders, arguments.attempts_folders),
        WEB_PROJECT / "dist",
        open_attempt_store(arguments.engine_root) if arguments.engine_root else None,
    )
    # Open event streams never end by themselves, so do not wait for them on Ctrl+C.
    uvicorn.run(app, host=HOST, port=arguments.port, timeout_graceful_shutdown=1)


if __name__ == "__main__":
    main()
