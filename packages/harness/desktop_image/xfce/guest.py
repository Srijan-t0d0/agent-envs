"""XFCE startup, readiness and short typing; other helpers come from guest_base."""

import json
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import guest_base as base

HOME = base.HOME
# Short plain text is typed key by key, so it leaves a cut file or copied text on
# the clipboard. Longer, multi-line or non-ASCII text is pasted, as in guest_base.
DIRECT_TYPE_LIMIT = 200
FILES = {"x": 200, "y": 120, "width": 960, "height": 520}


def out(*args):
    return base.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout.decode(
        "utf-8", "replace"
    )


def windows(name):
    try:
        return out("xdotool", "search", "--onlyvisible", "--class", name).split()
    except subprocess.CalledProcessError:
        return []


def named_window(name):
    """The one titled application window; helper windows have no title."""
    found = []
    for wid in windows(name):
        try:
            title = out("xdotool", "getwindowname", wid).strip()
            fields = dict(
                line.split("=", 1)
                for line in out(
                    "xdotool", "getwindowgeometry", "--shell", wid
                ).splitlines()
            )
        except subprocess.CalledProcessError:
            continue
        if title and int(fields["WIDTH"]) > 200:
            found.append(
                {
                    "id": wid,
                    "title": title,
                    **{
                        key.lower(): int(fields[key])
                        for key in ("X", "Y", "WIDTH", "HEIGHT")
                    },
                }
            )
    return found[0] if len(found) == 1 else None


def readiness():
    wm_id = out("xprop", "-root", "_NET_SUPPORTING_WM_CHECK").strip().rsplit(" ", 1)[-1]
    info = out("xdpyinfo")
    with socket.create_connection(("127.0.0.1", 5900), timeout=base.TIMEOUT):
        pass
    print(
        json.dumps(
            {
                "display": out("xdotool", "getdisplaygeometry").strip(),
                "depth": int(
                    next(
                        line.split(":", 1)[1].split()[0]
                        for line in info.splitlines()
                        if "depth of root window:" in line
                    )
                ),
                "wm": out("xprop", "-id", wm_id, "_NET_WM_NAME").strip(),
                "panel": bool(windows("xfce4-panel")),
                "desktop": bool(windows("xfdesktop")),
                "files": named_window("thunar"),
                "browser": named_window("firefox"),
                "started": (HOME / ".desktop-started").is_file(),
            }
        )
    )


def type_text():
    data = sys.stdin.buffer.read(16001)
    if len(data) <= DIRECT_TYPE_LIMIT and all(32 <= byte < 127 for byte in data):
        base.run(
            ["xdotool", "type", "--clearmodifiers", "--delay", "8", "--file", "-"],
            input=data,
            stderr=subprocess.PIPE,
        )
        return
    # guest_base reads stdin itself.
    read, write = os.pipe()
    os.write(write, data)
    os.close(write)
    os.dup2(read, 0)
    base.type_text()


def wait_for(what, ready, seconds=15):
    deadline = time.monotonic() + seconds
    while True:
        try:
            value = ready()
            if value:
                return value
        except (subprocess.SubprocessError, OSError):
            pass
        if time.monotonic() >= deadline:
            raise RuntimeError(what + " did not start")
        time.sleep(0.1)


def start():
    HOME.mkdir(parents=True, exist_ok=True)
    os.umask(0o077)
    runtime = Path(os.environ["XDG_RUNTIME_DIR"])
    runtime.mkdir(mode=0o700, exist_ok=True)
    bookmarks = HOME / ".config/gtk-3.0/bookmarks"
    bookmarks.parent.mkdir(parents=True, exist_ok=True)
    bookmarks.write_text("file:///workspace Work\n")
    core = []  # Losing one of these ends the desktop.
    shell = {}  # An agent can close these; a real session would restart them.

    def spawn(args):
        return subprocess.Popen(
            args,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    def stop(*_):
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    try:
        while not base.PASSWORD.is_file():
            time.sleep(0.1)
        core.append(
            spawn(["Xvfb", ":99", "-screen", "0", "1280x720x24", "-nolisten", "tcp"])
        )
        wait_for("Xvfb", lambda: out("xdotool", "getdisplaygeometry"))
        core.append(
            spawn(
                [
                    "dbus-daemon",
                    "--session",
                    "--nofork",
                    "--address=" + os.environ["DBUS_SESSION_BUS_ADDRESS"],
                ]
            )
        )
        wait_for("D-Bus", (runtime / "bus").exists)
        core.append(spawn(["xfwm4"]))
        wait_for(
            "xfwm4",
            lambda: "window id #" in out("xprop", "-root", "_NET_SUPPORTING_WM_CHECK"),
        )
        for args in (["xfsettingsd", "--no-daemon"], ["xfdesktop"], ["xfce4-panel"]):
            shell[args[0]] = (args, spawn(args))
        wait_for("panel", lambda: windows("xfce4-panel"))
        wait_for("desktop", lambda: windows("xfdesktop"))
        core.append(
            spawn(
                ["x11vnc", "-display", ":99", "-localhost", "-rfbport", "5900"]
                + ["-rfbauth", str(base.PASSWORD), "-viewonly", "-forever"]
                + ["-shared", "-noxdamage"]
            )
        )
        core.append(
            spawn(["websockify", "--web", "/usr/share/novnc", "6080", "127.0.0.1:5900"])
        )
        if os.environ.get("DESKTOP_APP_URL"):
            spawn(["/opt/desktop/browser.sh"])
            browser = wait_for("browser", lambda: named_window("firefox"), 40)["id"]
            # Fill the screen below the panel; this xdotool cannot maximize.
            base.run(["xdotool", "windowsize", browser, "1280", "666"])
            base.run(["xdotool", "windowmove", browser, "0", "28"])
        # The host seeds /workspace before it sends the password.
        spawn(["thunar", "/workspace"])
        files = wait_for("file manager", lambda: named_window("thunar"))["id"]
        size = [str(FILES[key]) for key in ("width", "height")]
        base.run(["xdotool", "windowsize", files, *size])
        base.run(["xdotool", "windowmove", files, str(FILES["x"]), str(FILES["y"])])
        base.run(["xdotool", "windowactivate", "--sync", files])
        (HOME / ".desktop-started").touch()
        while True:
            if any(child.poll() is not None for child in core):
                raise RuntimeError("desktop process exited")
            for name, (args, child) in list(shell.items()):
                if child.poll() is not None:
                    shell[name] = (args, spawn(args))
            time.sleep(0.5)
    finally:
        for child in reversed(core):
            if child.poll() is None:
                child.terminate()


if __name__ == "__main__":
    commands = {
        "start": start,
        "password": base.set_password,
        "screenshot": base.screenshot,
        "readiness": readiness,
        "type": type_text,
        "release": base.release,
    }
    try:
        if len(sys.argv) != 2 or sys.argv[1] not in commands:
            raise ValueError("expected a fixed guest command")
        commands[sys.argv[1]]()
    except (ValueError, RuntimeError, OSError, subprocess.SubprocessError) as exc:
        print("desktop helper: " + str(exc), file=sys.stderr)
        sys.exit(1)
