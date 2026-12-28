"""The Chatter web app, signed in as one seeded user for callers on a known address."""

from collections.abc import Awaitable, Callable
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles

from chatter.ui import create_ui_app


def create_app(
    db_url: str, frontend: Path, token: str, is_known_host: Callable[[str], bool]
) -> FastAPI:
    """Add the user's token to each request, so nobody who calls the app holds it.

    Anyone who reaches the app acts as that user. A request must therefore name a
    known host, and must not come from another web page or bring its own token.
    """
    if not token.isascii() or not token.isprintable() or not token or " " in token:
        raise ValueError("the token must be printable ASCII without spaces")
    app = create_ui_app(db_url)

    @app.middleware("http")
    async def act_as_user(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        headers = request.scope["headers"]

        def values(name: bytes) -> list[str]:
            return [v.decode("latin-1") for k, v in headers if k.lower() == name]

        hosts = values(b"host")
        if (
            len(hosts) != 1
            or not is_known_host(hosts[0])
            or values(b"origin") not in ([], [f"http://{hosts[0]}"])
            or values(b"authorization")
            or "cross-site" in map(str.lower, values(b"sec-fetch-site"))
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
