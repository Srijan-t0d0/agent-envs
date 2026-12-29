"""The desktop's server and its client, over a real connection on this machine."""

import asyncio
import sys
import threading
from collections.abc import Iterator

import pytest

from harness import desktop_server
from harness.desktop_client import desktop_server_opened


@pytest.fixture
def url() -> Iterator[str]:
    server = desktop_server.make_server("127.0.0.1", 0, "secret")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def send(url: str, *args: str, data: bytes = b"", password: str = "secret") -> bytes:
    async def main() -> bytes:
        async with desktop_server_opened(url, password) as run_inside:
            return await run_inside("main", *args, data=data, timeout=10)

    return asyncio.run(main())


def test_input_and_output_arrive_as_they_were_sent(
    url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(desktop_server, "is_allowed", lambda args: True)
    echo = "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read())"
    data = bytes(range(256))
    assert send(url, sys.executable, "-c", echo, data=data) == data
    with pytest.raises(RuntimeError, match="went wrong"):
        send(url, sys.executable, "-c", "raise SystemExit('went wrong')")


def test_only_the_password_opens_it(url: str) -> None:
    with pytest.raises(RuntimeError, match="wrong password"):
        send(url, "xdotool", "getdisplaygeometry", password="guess")


@pytest.mark.parametrize(
    "args",
    [
        ["sh", "-c", "id"],
        ["xdotool", "mousemove", "1", "1", "exec", "sh"],
        [*desktop_server.GUEST, "start"],
        [*desktop_server.GUEST],
        [],
    ],
)
def test_only_desktop_programs_run(url: str, args: list[str]) -> None:
    assert not desktop_server.is_allowed(args)
    if args:
        with pytest.raises(RuntimeError, match="not a desktop program"):
            send(url, *args)
