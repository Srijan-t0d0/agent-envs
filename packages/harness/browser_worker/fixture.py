"""Loopback-only synthetic form fixture with independently persisted submissions."""

import html
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, ClassVar, cast, override

# Synthetic page posts form values to this fixture, not to an external service.
# Its input listener tracks JS state separately, so changing only the DOM value misses real input events.
PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>Synthetic fixture</title>
<style>body{font:16px Arial;margin:0}main{padding:40px}input{position:absolute;left:170px;top:190px;width:260px;height:32px;box-sizing:border-box}button{position:absolute;left:440px;top:190px;height:32px}</style></head>
<body><main><h1>Synthetic fixture</h1><p>Enter Hello synthetic world and submit it.</p>
<form id="form"><label for="value">Message</label><input id="value" autocomplete="off"><button type="submit">Submit</button></form>
<h2>Submitted messages</h2><ul id="messages">%s</ul></main>
<script>const input = document.querySelector('#value'); let value = '';
input.addEventListener('input', () => { value = input.value; });
document.querySelector('#form').addEventListener('submit', async e => {
 e.preventDefault(); const submitted = value;
 const r = await fetch('/submit', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({value:submitted})});
 if (r.ok) { const li=document.createElement('li'); li.textContent=submitted; document.querySelector('#messages').appendChild(li); if (value === submitted) { value = ''; input.value = value; } }
});</script></body></html>"""


# Replace complete snapshots atomically so independent readers never see partial JSON.
def atomic_json(path: Path, value: dict[str, Any]) -> None:
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    os.replace(temp, path)


# Own the submission state and publish the loopback address for trusted setup.
class FixtureServer(ThreadingHTTPServer):
    def __init__(self, state_dir: Path) -> None:
        self.state_path = state_dir / "state.json"
        state_dir.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()
        self.submissions: list[str] = []
        atomic_json(self.state_path, {"submissions": self.submissions})
        super().__init__(("127.0.0.1", 0), Handler)
        atomic_json(
            state_dir / "ready.json", {"url": f"http://127.0.0.1:{self.server_port}/"}
        )


# Serve the synthetic form and validate all requests from the browser namespace.
class Handler(BaseHTTPRequestHandler):
    timeout: ClassVar[float | None] = 2.0

    # Render a consistent snapshot and escape stored user input as HTML.
    def do_GET(self) -> None:
        if self.path != "/":
            self.send_error(404)
            return
        server = cast(FixtureServer, self.server)
        with server.lock:
            items = "".join(
                f"<li>{html.escape(value)}</li>" for value in server.submissions
            )
        self.respond(200, (PAGE % items).encode(), "text/html; charset=utf-8")

    # Accept only bounded, complete JSON submissions at the fixture endpoint.
    def do_POST(self) -> None:
        if self.path != "/submit":
            self.send_error(404)
            return
        try:
            length = int(self.headers.get("Content-Length", ""))
            if (
                length < 0
                or length > 32768
                or self.headers.get("Transfer-Encoding") is not None
            ):
                raise ValueError("invalid body length")
            body = self.rfile.read(length)
            if len(body) != length:
                raise ValueError("incomplete body")
            data = json.loads(body)
            if (
                not isinstance(data, dict)
                or not isinstance(data.get("value"), str)
                or len(data["value"]) > 4000
            ):
                raise ValueError("invalid value")
            # JSON can contain lone surrogates that would break later UTF-8 HTML rendering.
            data["value"].encode("utf-8")
        except (ValueError, UnicodeDecodeError, UnicodeEncodeError):
            self.send_error(400)
            return
        # Serialize concurrent updates and persist before publishing the new state.
        server = cast(FixtureServer, self.server)
        with server.lock:
            if len(server.submissions) >= 100:
                self.send_error(409)
                return
            # Limit serialized bytes too: Unicode and JSON escaping can outgrow character counts.
            updated = server.submissions + [data["value"]]
            if (
                len(
                    json.dumps({"submissions": updated}, ensure_ascii=False).encode(
                        "utf-8"
                    )
                )
                > 1024 * 1024
            ):
                self.send_error(409)
                return
            atomic_json(server.state_path, {"submissions": updated})
            server.submissions = updated
        self.respond(200, b"{}", "application/json")

    # Send explicit framing and content type for each successful response.
    def respond(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    # Keep request data out of the process's default HTTP access log.
    @override
    def log_message(self, format: str, *args: Any) -> None:
        pass


# Serve until the owning container stops, then release the listening socket.
if __name__ == "__main__":
    server = FixtureServer(Path("/work"))
    try:
        server.serve_forever()
    finally:
        server.server_close()
