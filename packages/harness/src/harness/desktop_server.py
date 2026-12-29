"""Runs mouse, keyboard and screenshot programs on the desktop for whoever has the password.

An agent on another machine sends each program here in one HTTP request and gets back what
it printed. It runs inside the desktop's container, started by desktop_trial.py. Standard
library only: the image holds this file, not the harness package.
"""

import base64
import hmac
import json
import os
import subprocess
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = 8081
PASSWORD_NAME = "DESKTOP_SERVER_PASSWORD"
GUEST = ["/usr/bin/python3", "/opt/desktop/guest.py"]
GUEST_COMMANDS = {"readiness", "screenshot", "type", "release"}
LONGEST_REQUEST = 65536
PROGRAM_SECONDS = 20


def is_allowed(args: list[str]) -> bool:
    if args[:1] == ["xdotool"]:
        return "exec" not in args  # it would start any other program
    return args[:2] == GUEST and len(args) == 3 and args[2] in GUEST_COMMANDS


class Handler(BaseHTTPRequestHandler):
    """Each connection carries one request, so no request is ever sent again by itself."""

    timeout = 30  # for a client that connects and then says nothing
    password: str

    def do_POST(self) -> None:
        given = self.headers.get("Authorization", "")
        if not hmac.compare_digest(given.encode(), f"Bearer {self.password}".encode()):
            return self.answer(401, b"wrong password")
        length = int(self.headers.get("Content-Length", 0))
        if length > LONGEST_REQUEST:
            return self.answer(413, b"too long")
        request = json.loads(self.rfile.read(length))
        if not is_allowed(request["args"]):
            return self.answer(403, b"not a desktop program")
        try:
            done = subprocess.run(
                request["args"],
                input=base64.b64decode(request["data"]),
                capture_output=True,
                timeout=PROGRAM_SECONDS,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            return self.answer(500, type(error).__name__.encode())
        if done.returncode != 0:
            return self.answer(500, done.stderr[-300:])
        self.answer(200, done.stdout)

    def answer(self, status: int, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        pass


def make_server(address: str, port: int, password: str) -> ThreadingHTTPServer:
    if not password:
        raise ValueError("the desktop server needs a password")
    handler = type("PasswordHandler", (Handler,), {"password": password})
    return ThreadingHTTPServer((address, port), handler)


if __name__ == "__main__":
    # Programs on the desktop inherit the environment, and none needs the password.
    make_server("0.0.0.0", PORT, os.environ.pop(PASSWORD_NAME)).serve_forever()
