"""Loopback-only Chatter UI with a server-held synthetic credential."""

import argparse
import os
from collections.abc import Awaitable, Callable
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles

from chatter.ui import create_ui_app


def create_app(db_url: str, frontend: str | Path, port: int) -> FastAPI:
    """Wrap the existing UI app without replacing its database lifespan."""
    token = os.environ["CHATTER_TEST_TOKEN"]
    if not token or any(ord(c) < 33 or ord(c) > 126 for c in token):
        raise ValueError("CHATTER_TEST_TOKEN must be a nonempty ASCII token")
    origin = f"http://127.0.0.1:{port}"
    app = create_ui_app(db_url)

    @app.middleware("http")
    async def local_only(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        headers = request.scope["headers"]
        hosts = [v for k, v in headers if k.lower() == b"host"]
        origins = [v for k, v in headers if k.lower() == b"origin"]
        if (
            hosts != [f"127.0.0.1:{port}".encode()]
            or (origins and origins != [origin.encode()])
            or any(k.lower() == b"authorization" for k, _ in headers)
            or any(
                k.lower() == b"sec-fetch-site" and v.lower() == b"cross-site"
                for k, v in headers
            )
        ):
            return PlainTextResponse("Local requests only.", status_code=403)
        if request.url.path.startswith(("/api/", "/ui/")):
            request.scope["headers"] = [
                *headers,
                (b"authorization", f"Bearer {token}".encode()),
            ]
        return await call_next(request)

    app.mount("/", StaticFiles(directory=frontend, html=True), name="frontend")
    return app


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--owner", required=True, help="attempt ownership marker for process tracking"
    )
    parser.add_argument(
        "--port", type=int, required=True, help="loopback HTTP port (1-65535)"
    )
    parser.add_argument(
        "--frontend",
        type=Path,
        required=True,
        help="directory containing the built Chatter frontend",
    )
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    app = create_app(os.environ["CHATTER_DATABASE_URL"], args.frontend, args.port)
    uvicorn.run(
        app,
        host="127.0.0.1",
        port=args.port,
        timeout_graceful_shutdown=5,
        access_log=False,
    )


if __name__ == "__main__":
    main()
