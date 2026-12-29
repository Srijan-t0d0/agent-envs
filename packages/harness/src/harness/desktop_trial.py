"""The XFCE desktop as the main container of a task; runs inside that container.

start   is the container's command. It seeds the observer password, which is what lets
        the desktop start, and stays up after the desktop has been stopped. If it gets
        a password for desktop_server.py, it starts that too.
finish  is the task's collect hook, run once the agent has ended. It stops everything
        on the desktop, so nothing can still write, and saves the workspace.

If the desktop crashes, the container stops, finish cannot run and there are no final
files. The grader then gives no reward, rather than blaming the agent with a 0.

Standard library only: the image holds this file, not the harness package.
"""

import os
import secrets
import signal
import subprocess
import sys
import time
from pathlib import Path

from harness.desktop_files import READ_TREE
from harness.desktop_server import PASSWORD_NAME

GUEST = ("/usr/bin/python3", "/opt/desktop/guest.py")
EVIDENCE = Path("/desktop-evidence")
FINISHING = EVIDENCE / "finishing"
FINAL = "workspace.tar"


def start() -> None:
    subprocess.run(
        [*GUEST, "password"], input=secrets.token_urlsafe(6).encode(), check=True
    )
    if PASSWORD_NAME in os.environ:
        subprocess.Popen([sys.executable, "-m", "harness.desktop_server"])
    # Programs on the desktop inherit the environment, and none needs the password.
    env = {key: value for key, value in os.environ.items() if key != PASSWORD_NAME}
    desktop = subprocess.Popen([*GUEST, "start"], env=env)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    # As process 1 this also collects every process the desktop leaves behind.
    while True:
        try:
            ended, _ = os.wait()
        except ChildProcessError:
            time.sleep(1)
            continue
        if ended == desktop.pid and not FINISHING.exists():
            sys.exit("the desktop stopped before the trial was finished")


def _ancestors() -> set[int]:
    found, pid = set(), os.getpid()
    while pid > 0:
        found.add(pid)
        stat = Path(f"/proc/{pid}/stat").read_text()
        # The name in brackets may hold spaces; the parent is the second field after it.
        pid = int(stat.rpartition(")")[2].split()[1])
    return found


def _others() -> list[int]:
    """Every live process except the container's first and this command itself."""
    keep = {1, *_ancestors()}
    found = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit() or int(entry.name) in keep:
            continue
        try:
            state = (entry / "stat").read_text().rpartition(")")[2].split()[0]
        except OSError:
            continue
        if state != "Z":
            found.append(int(entry.name))
    return found


def finish(seconds: float = 20) -> None:
    FINISHING.touch()
    deadline = time.monotonic() + seconds
    while others := _others():
        if time.monotonic() > deadline:
            sys.exit(f"processes {others} did not stop")
        for pid in others:
            try:
                os.kill(pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                # Gone, or a health check that Docker is starting: for a moment that
                # is a root process. Look again; the deadline catches one that stays.
                pass
        time.sleep(0.05)
    part = EVIDENCE / f"{FINAL}.part"
    with part.open("wb") as archive:
        subprocess.run([sys.executable, "-c", READ_TREE], stdout=archive, check=True)
    part.replace(EVIDENCE / FINAL)


if __name__ == "__main__":
    {"start": start, "finish": finish}[sys.argv[1]]()
