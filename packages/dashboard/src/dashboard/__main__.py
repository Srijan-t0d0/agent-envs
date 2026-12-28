"""Serve the dashboard on this machine: dashboard JOBS_DIR... [--evidence DIR]"""

import argparse
import subprocess
from pathlib import Path

import uvicorn

from dashboard.app import create_app
from dashboard.job_store import JobStore

HOST = "127.0.0.1"
WEB_PROJECT = Path(__file__).resolve().parents[4] / "apps" / "dashboard-web"


def existing_folder(argument: str) -> Path:
    path = Path(argument)
    if not path.is_dir():
        raise argparse.ArgumentTypeError(f"not a folder: {argument}")
    return path


def build_web_page() -> None:
    if not (WEB_PROJECT / "node_modules").is_dir():
        subprocess.run(["npm", "ci"], cwd=WEB_PROJECT, check=True)
    subprocess.run(["npm", "run", "build"], cwd=WEB_PROJECT, check=True)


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
    parser.add_argument("--port", type=int, default=8090)
    parser.add_argument("--build", action="store_true", help="rebuild the web page")
    arguments = parser.parse_args()
    if arguments.build or not (WEB_PROJECT / "dist" / "index.html").is_file():
        build_web_page()
    app = create_app(
        JobStore(arguments.jobs_folders, arguments.attempts_folders),
        WEB_PROJECT / "dist",
    )
    # Open event streams never end by themselves, so do not wait for them on Ctrl+C.
    uvicorn.run(app, host=HOST, port=arguments.port, timeout_graceful_shutdown=1)


if __name__ == "__main__":
    main()
