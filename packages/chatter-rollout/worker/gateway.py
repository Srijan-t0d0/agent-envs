"""Trusted loopback HTTP-to-stdio gateway. No network route or credentials."""

import base64
import json
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import override

LIMIT = 2 * 1024 * 1024


class Gateway(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    @override
    def log_message(self, format: str, *args: object) -> None:
        pass

    def do_GET(self) -> None:
        self.forward()

    def do_POST(self) -> None:
        self.forward()

    def forward(self) -> None:
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if (
                not 0 <= length <= 65536
                or self.headers.get("Transfer-Encoding") is not None
                or not self.path.startswith("/")
                or self.path.startswith("//")
            ):
                self.send_error(400)
                return
            self.connection.settimeout(5)
            body = self.rfile.read(length)
            if len(body) != length:
                self.send_error(400)
                return
            print(
                json.dumps(
                    {
                        "method": self.command,
                        "path": self.path,
                        "content_type": self.headers.get("Content-Type"),
                        "origin": self.headers.get("Origin"),
                        "body": base64.b64encode(body).decode(),
                    }
                ),
                flush=True,
            )
            raw = sys.stdin.buffer.readline(4 * LIMIT)
            response = json.loads(raw)
            payload = base64.b64decode(response["body"], validate=True)
            if len(payload) > LIMIT:
                raise ValueError("Response quota exceeded")
            self.send_response(response["status"])
            self.send_header("Content-Type", response["content_type"])
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        except (ValueError, OSError, KeyError):
            self.close_connection = True


if __name__ == "__main__":
    server = HTTPServer(("127.0.0.1", 8080), Gateway)
    print(json.dumps({"ready": "http://127.0.0.1:8080/"}), flush=True)
    server.serve_forever()
