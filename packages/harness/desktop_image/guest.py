"""Fixed desktop lifecycle and input protocol; see README.md."""

import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HOME = Path("/home/desktop")
PASSWORD = HOME / ".vnc/passwd"
TIMEOUT = 5


def run(args, **kwargs):
    return subprocess.run(args, check=True, timeout=TIMEOUT, **kwargs)


def password_bytes(data):
    if not 1 <= len(data) <= 8 or any(c < 32 or c > 126 for c in data):
        raise ValueError(
            "password must be 1-8 printable ASCII bytes, without a newline"
        )
    return data


def set_password():
    password = password_bytes(sys.stdin.buffer.read(9))
    encoded = run(
        [
            "openssl",
            "enc",
            "-des-ecb",
            "-provider",
            "legacy",
            "-K",
            "e84ad660c4721ae0",
            "-nopad",
        ],
        input=password.ljust(8, b"\0"),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    ).stdout
    PASSWORD.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=PASSWORD.parent, prefix=".passwd-")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(encoded)
        os.replace(name, PASSWORD)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def window():
    ids = run(
        ["xdotool", "search", "--onlyvisible", "--class", "Mousepad"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    ).stdout.splitlines()
    if len(ids) != 1:
        raise RuntimeError("expected one visible Mousepad window")
    return ids[0].decode("ascii")


def readiness():
    wid = window()
    geometry = run(
        ["xdotool", "getwindowgeometry", "--shell", wid], stdout=subprocess.PIPE
    ).stdout.decode("ascii")
    fields = dict(line.split("=", 1) for line in geometry.splitlines() if "=" in line)
    display = (
        run(["xdotool", "getdisplaygeometry"], stdout=subprocess.PIPE)
        .stdout.decode()
        .strip()
    )
    wm_property = (
        run(["xprop", "-root", "_NET_SUPPORTING_WM_CHECK"], stdout=subprocess.PIPE)
        .stdout.decode()
        .strip()
    )
    wm_id = wm_property.rsplit(" ", 1)[-1]
    wm = (
        run(["xprop", "-id", wm_id, "_NET_WM_NAME"], stdout=subprocess.PIPE)
        .stdout.decode()
        .strip()
    )
    info = run(["xdpyinfo"], stdout=subprocess.PIPE).stdout.decode("ascii", "replace")
    depth = int(
        next(
            line.split(":", 1)[1].split()[0]
            for line in info.splitlines()
            if "depth of root window:" in line
        )
    )
    for port in (5900,):
        with socket.create_connection(("127.0.0.1", port), timeout=TIMEOUT):
            pass
    title = (
        run(["xdotool", "getwindowname", wid], stdout=subprocess.PIPE)
        .stdout.decode("utf-8", "replace")
        .strip()
    )
    print(
        json.dumps(
            {
                "display": display,
                "depth": depth,
                "wm": wm,
                "editor": {
                    "id": wid,
                    "title": title,
                    "x": int(fields["X"]),
                    "y": int(fields["Y"]),
                    "width": int(fields["WIDTH"]),
                    "height": int(fields["HEIGHT"]),
                },
            }
        )
    )


def screenshot():
    from PIL import Image

    with tempfile.TemporaryDirectory(dir=HOME) as tmp:
        path = str(Path(tmp) / "capture.png")
        run(["scrot", path], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        with Image.open(path) as image:
            clean = Image.new("RGB", image.size)
            clean.paste(image.convert("RGB"))
            clean.save(sys.stdout.buffer, format="PNG")


def type_text():
    data = sys.stdin.buffer.read(16001)
    if len(data) > 16000:
        raise ValueError("text exceeds 16000 bytes")
    data.decode("utf-8")
    try:
        run(
            ["xclip", "-selection", "clipboard", "-i"],
            input=data,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        run(["xdotool", "key", "--clearmodifiers", "ctrl+v"], stderr=subprocess.PIPE)
        time.sleep(0.2)
    finally:
        run(
            ["xclip", "-selection", "clipboard", "-i"],
            input=b"",
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )


def release():
    for key in (
        "Shift_L",
        "Shift_R",
        "Control_L",
        "Control_R",
        "Alt_L",
        "Alt_R",
        "Super_L",
        "Super_R",
        "Meta_L",
        "Meta_R",
    ):
        run(["xdotool", "keyup", key], stderr=subprocess.PIPE)
    for button in range(1, 6):
        run(["xdotool", "mouseup", str(button)], stderr=subprocess.PIPE)


def start():
    HOME.mkdir(parents=True, exist_ok=True)
    os.umask(0o077)
    Path(os.environ["XDG_RUNTIME_DIR"]).mkdir(mode=0o700, exist_ok=True)
    config = HOME / ".config/openbox/rc.xml"
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text('<openbox_config xmlns="http://openbox.org/3.4/rc"/>')
    children = []

    def spawn(name, args):
        child = subprocess.Popen(
            args,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        children.append(child)
        (HOME / (name + ".pid")).write_text(str(child.pid) + "\n")

    def stop(*_):
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    try:
        # The host owns the startup deadline and supplies the password through exec stdin.
        while not PASSWORD.is_file():
            time.sleep(0.1)
        spawn(
            "xvfb", ["Xvfb", ":99", "-screen", "0", "1280x720x24", "-nolisten", "tcp"]
        )
        deadline = time.monotonic() + 10
        while True:
            try:
                run(
                    ["xdotool", "getdisplaygeometry"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                break
            except (subprocess.SubprocessError, OSError):
                if time.monotonic() >= deadline:
                    raise RuntimeError("Xvfb did not start")
                time.sleep(0.1)
        spawn("openbox", ["openbox"])
        deadline = time.monotonic() + 10
        while True:
            prop = run(
                ["xprop", "-root", "_NET_SUPPORTING_WM_CHECK"], stdout=subprocess.PIPE
            ).stdout
            if b"window id #" in prop and not prop.rstrip().endswith(b"0x0"):
                break
            if time.monotonic() >= deadline:
                raise RuntimeError("Openbox did not start")
            time.sleep(0.1)
        spawn("mousepad", ["mousepad", "--disable-server"])
        deadline = time.monotonic() + 10
        while True:
            try:
                wid = window()
                break
            except (subprocess.SubprocessError, RuntimeError):
                if time.monotonic() >= deadline:
                    raise RuntimeError("Mousepad did not start")
                time.sleep(0.1)
        run(["xdotool", "windowsize", wid, "1000", "600"])
        run(["xdotool", "windowmove", wid, "40", "40"])
        run(["xdotool", "windowactivate", "--sync", wid])
        spawn(
            "x11vnc",
            [
                "x11vnc",
                "-display",
                ":99",
                "-localhost",
                "-rfbport",
                "5900",
                "-rfbauth",
                str(PASSWORD),
                "-viewonly",
                "-forever",
                "-shared",
                "-noxdamage",
            ],
        )
        spawn(
            "websockify",
            ["websockify", "--web", "/usr/share/novnc", "6080", "127.0.0.1:5900"],
        )
        while True:
            if any(child.poll() is not None for child in children):
                raise RuntimeError("desktop process exited")
            time.sleep(0.5)
    finally:
        for child in reversed(children):
            if child.poll() is None:
                child.terminate()
        for child in reversed(children):
            try:
                child.wait(timeout=2)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


def selftest():
    assert password_bytes(b"abc123") == b"abc123"
    for value in (b"", b"123456789", b"abc\n", b"\x00"):
        try:
            password_bytes(value)
        except ValueError:
            continue
        raise AssertionError("invalid password accepted")
    print("selftest ok")


if __name__ == "__main__":
    commands = {
        "start": start,
        "password": set_password,
        "screenshot": screenshot,
        "readiness": readiness,
        "type": type_text,
        "release": release,
        "selftest": selftest,
    }
    try:
        if len(sys.argv) != 2 or sys.argv[1] not in commands:
            raise ValueError("expected a fixed guest command")
        commands[sys.argv[1]]()
    except (ValueError, RuntimeError, OSError, subprocess.SubprocessError) as exc:
        print("desktop helper: " + str(exc), file=sys.stderr)
        sys.exit(1)
