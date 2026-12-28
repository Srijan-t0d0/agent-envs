import asyncio
import base64
import json
import struct
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from itertools import pairwise
from pathlib import Path
from typing import Any, override
from unittest.mock import AsyncMock, MagicMock
from urllib.request import urlopen

import pytest

pytest.importorskip("playwright")
from playwright.async_api import Page

from harness import visual
from harness.evidence import reconstruct_input
from harness.provider import Message, ScriptedProvider


def test_tool_schema_accepts_openai_object_root_without_weakening_actions() -> None:
    schema = visual.TOOLS[0]["function"]["parameters"]
    assert schema["type"] == "object"
    assert not {"oneOf", "anyOf", "allOf", "enum", "const", "not"}.intersection(schema)
    assert schema["properties"]["kind"]["enum"] == [
        "click",
        "type",
        "press",
        "scroll",
        "wait",
        "done",
    ]
    assert schema["additionalProperties"] is False
    for value in (
        {"kind": "click"},
        {"kind": "done", "x": 1},
        {"kind": "click", "x": 1280, "y": 0},
    ):
        with pytest.raises(ValueError):
            visual.ACTION.validate_python(value)


@pytest.fixture
def app(tmp_path: Path) -> Iterator[tuple[str, list[str]]]:
    # Local fixture records submissions and requests independently of browser evidence.
    state_path = tmp_path / "server-state.json"
    received: list[str] = []
    get_paths: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            get_paths.append(self.path)
            (tmp_path / "server-requests.json").write_text(json.dumps(get_paths))
            body = b"""<!doctype html><html><body>
                <form id="form"><input id="text" style="position:absolute;left:20px;top:20px;width:300px;height:40px">
                <button type="submit" style="position:absolute;left:20px;top:100px">Submit</button></form>
                <a href="http://localhost:PORT/escape" style="position:absolute;left:20px;top:160px">Escape</a>
                <script>
                let value = '';
                document.querySelector('#text').addEventListener('input', e => value = e.target.value);
                document.querySelector('#form').addEventListener('submit', e => {
                    e.preventDefault(); fetch('/submit', {method:'POST', body:value});
                });
                </script></body></html>""".replace(
                b"PORT", str(server.server_port).encode()
            )
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self) -> None:
            received.append(
                self.rfile.read(int(self.headers["Content-Length"])).decode()
            )
            state_path.write_text(json.dumps(received))
            self.send_response(204)
            self.end_headers()

        @override
        def log_message(self, format: str, *args: Any) -> None:
            pass

    # Bind an ephemeral loopback port and always shut down the test server.
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/", received
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def call(arguments: str, ident: str = "id", name: str = "computer_action") -> Message:
    # Construct tool calls with raw arguments for valid and malformed scenarios.
    return {
        "id": ident,
        "type": "function",
        "function": {"name": name, "arguments": arguments},
    }


def reply(*calls: Message) -> Message:
    # Script assistant replies with any number of tool calls.
    return {"role": "assistant", "content": None, "tool_calls": list(calls)}


def action(value: dict[str, Any], ident: str = "id") -> Message:
    # Encode a visual action in the provider's normal tool-call shape.
    return reply(call(json.dumps(value), ident))


def evidence(path: Path) -> tuple[Message, list[Message]]:
    # Verify terminal evidence references a real screenshot without embedding image data.
    summary = json.loads((path / "summary.json").read_text())
    rows = [
        json.loads(line)
        for line in (path / "trajectory.jsonl").read_text().splitlines()
    ]
    assert rows[-1]["event"] == "terminal"
    assert summary["final_observation_id"]
    image = (path / f"{summary['final_observation_id']}.png").read_bytes()
    assert image[:8] == b"\x89PNG\r\n\x1a\n"
    assert struct.unpack(">II", image[16:24]) == (1280, 720)
    assert not summary["cleanup_errors"]
    assert "data:image/" not in (path / "trajectory.jsonl").read_text()
    assert "data:image/" not in (path / "summary.json").read_text()
    return summary, rows


def test_real_browser_actions_and_images(
    app: tuple[str, list[str]], tmp_path: Path
) -> None:
    # Drive the real local form through coordinates and keyboard input.
    url, received = app
    provider = ScriptedProvider(
        [
            action({"kind": "click", "x": 80, "y": 40}, "click"),
            action({"kind": "type", "text": "input event text"}, "type"),
            action({"kind": "press", "key": "Enter"}, "enter"),
            action({"kind": "done"}, "done"),
        ]
    )
    pages: list[Page] = []

    async def ready(page: Page) -> None:
        pages.append(page)

    path = tmp_path / "run"
    result = asyncio.run(
        visual.run_visual(provider, "submit text", url, path, ready=ready)
    )
    summary, rows = evidence(path)
    assert result["stop_reason"] == summary["stop_reason"] == "done"
    assert received == ["input event text"]
    assert json.loads((tmp_path / "server-state.json").read_text()) == received
    steps = [row for row in rows if row["event"] == "decision"]
    assert steps[0]["observation_id"] == summary["initial_observation_id"]
    # Each decision must chain observations and reconstruct the exact provider history.
    for previous, following in pairwise(steps):
        assert previous["next_observation_id"] == following["observation_id"]
    for index, history in enumerate(provider.seen, 1):
        reconstructed, tools = reconstruct_input(path, index)
        assert reconstructed == history
        assert tools == visual.TOOLS
    assert pages[0].is_closed()
    assert urlopen(url, timeout=2).status == 200
    assert [r["execution"]["status"] for r in rows if r["event"] == "decision"] == [
        "operation_returned",
        "operation_returned",
        "operation_returned",
        "done_declared",
    ]
    # Provider image payloads must match their separately stored evidence files.
    for history in provider.seen:
        for message in history:
            if isinstance(message.get("content"), list):
                content = message["content"]
                ident = content[0]["text"].split()[2].rstrip(".")
                encoded = content[1]["image_url"]["url"].split(",", 1)[1]
                assert base64.b64decode(encoded) == (path / f"{ident}.png").read_bytes()


# Invalid shapes, coordinates, keys, and commands cover the action trust boundary.
INVALID = [
    ("{", "computer_action"),
    ("[]", "computer_action"),
    ("null", "computer_action"),
    ('{"kind":"click","x":true,"y":0}', "computer_action"),
    ('{"kind":"click","x":1280,"y":0}', "computer_action"),
    ('{"kind":"click","x":0,"y":-1}', "computer_action"),
    ('{"kind":"click","x":0,"y":0,"extra":1}', "computer_action"),
    ('{"kind":"click","x":0,"x":1,"y":0}', "computer_action"),
    ('{"kind":"click","x":NaN,"y":0}', "computer_action"),
    ('{"kind":"type","text":' + json.dumps("x" * 4001) + "}", "computer_action"),
    ('{"kind":"press","key":"F12"}', "computer_action"),
    ('{"kind":"scroll","x":1,"y":1,"delta_y":0}', "computer_action"),
    ('{"kind":"wait","ms":1001}', "computer_action"),
    ('{"kind":"done"}', "other"),
    ('{"kind":"click","x":0.5,"y":0}', "computer_action"),
    ('{"kind":"click","x":0,"y":720}', "computer_action"),
    ('{"kind":"click","x":-1,"y":0}', "computer_action"),
    ('{"kind":"click","x":Infinity,"y":0}', "computer_action"),
    ('{"kind":"scroll","x":1280,"y":0,"delta_y":1}', "computer_action"),
    ('{"kind":"scroll","x":0,"y":720,"delta_y":1}', "computer_action"),
    ('{"kind":"scroll","x":0,"y":0,"delta_y":721}', "computer_action"),
    ('{"kind":"scroll","x":0,"y":0,"delta_y":-721}', "computer_action"),
    ('{"kind":"scroll","x":0,"y":0,"delta_y":true}', "computer_action"),
    ('{"kind":"wait","ms":true}', "computer_action"),
    ('{"kind":"wait","ms":-1}', "computer_action"),
    ('{"kind":"wait","ms":0.5}', "computer_action"),
    ('{"kind":"press","key":"Control+L"}', "computer_action"),
    ('{"kind":"press","key":"Enter","text":"extra"}', "computer_action"),
    ('{"kind":"done","extra":1}', "computer_action"),
    ('{"kind":"navigate","url":"http://localhost/"}', "computer_action"),
    ('{"kind":"type","text":false}', "computer_action"),
]


@pytest.mark.parametrize(("arguments", "name"), INVALID)
def test_parse_invalid(arguments: str, name: str) -> None:
    # Reject malformed or out-of-policy actions before execution.
    with pytest.raises((ValueError, TypeError)):
        visual.parse_action(call(arguments, name=name))


def test_rejections_limit_and_no_execution(
    app: tuple[str, list[str]], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Invalid decisions consume the limit but must never reach the executor.
    async def forbidden(page: Page, item: visual.ComputerAction) -> None:
        pytest.fail("invalid action executed")

    monkeypatch.setattr(visual, "execute", forbidden)
    provider = ScriptedProvider(
        [reply(call(args, str(i), name)) for i, (args, name) in enumerate(INVALID)]
    )
    path = tmp_path / "invalid"
    result = asyncio.run(
        visual.run_visual(provider, "test", app[0], path, action_limit=len(INVALID))
    )
    assert result["stop_reason"] == "decision_limit"
    assert result["decisions"] == len(INVALID)
    _, rows = evidence(path)
    assert all(
        r["execution"]["status"] == "rejected" for r in rows if r["event"] == "decision"
    )
    assert app[1] == []


def test_multiple_none_then_recovery(
    app: tuple[str, list[str]], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Multiple or missing calls are rejected; a subsequent done action can recover.
    async def forbidden(page: Page, item: visual.ComputerAction) -> None:
        pytest.fail("rejected action executed")

    monkeypatch.setattr(visual, "execute", forbidden)
    provider = ScriptedProvider(
        [
            reply(
                call('{"kind":"click","x":40,"y":40}', "a"),
                call('{"kind":"done"}', "b"),
            ),
            reply(),
            action({"kind": "done"}, "c"),
        ]
    )
    path = tmp_path / "recovery"
    result = asyncio.run(visual.run_visual(provider, "test", app[0], path))
    assert result["stop_reason"] == "done"
    history = provider.seen[1]
    assert [m["tool_call_id"] for m in history if m["role"] == "tool"] == ["a", "b"]
    assert all("rejected" in m["content"] for m in history if m["role"] == "tool")
    assert [m["tool_call_id"] for m in provider.seen[2] if m["role"] == "tool"] == [
        "a",
        "b",
    ]
    _, rows = evidence(path)
    assert [r["execution"]["status"] for r in rows if r["event"] == "decision"] == [
        "rejected",
        "rejected",
        "done_declared",
    ]
    assert app[1] == []


@pytest.mark.parametrize(
    "bad",
    [
        {
            "type": "function",
            "function": {"name": "computer_action", "arguments": "{}"},
        },
        call("{}", ""),
        [call("{}", "same"), call("{}", "same")],
        {
            "id": "a",
            "type": "function",
            "function": {"name": "computer_action", "arguments": {}},
        },
        {
            "id": "a",
            "type": "other",
            "function": {"name": "computer_action", "arguments": "{}"},
        },
        {"id": "a", "type": "function", "function": {"arguments": "{}"}},
        "not a call",
    ],
)
def test_protocol_errors(app: tuple[str, list[str]], tmp_path: Path, bad: Any) -> None:
    # Invalid protocol envelopes stop before interacting with the fixture.
    calls = bad if isinstance(bad, list) else [bad]
    provider = ScriptedProvider([reply(*calls)])
    path = tmp_path / "protocol"
    result = asyncio.run(visual.run_visual(provider, "test", app[0], path))
    assert result["stop_reason"] == "protocol_error"
    assert result["error"]["type"] == "ProtocolError"
    evidence(path)
    assert app[1] == []


@pytest.mark.parametrize("failure", ["provider", "browser", "timeout", "cancel"])
def test_failure_cleanup(
    app: tuple[str, list[str]],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failure: str,
) -> None:
    # Inject each failure at a controlled point and retain the page for cleanup checks.
    entered = asyncio.Event()
    pages: list[Page] = []

    class FailingProvider(ScriptedProvider):
        @override
        async def complete(
            self, messages: list[Message], tools: list[Message]
        ) -> Message:
            if failure == "provider":
                raise RuntimeError("private failure body")
            if failure in {"timeout", "cancel"}:
                entered.set()
                await asyncio.sleep(60)
            return await super().complete(messages, tools)

    async def ready(page: Page) -> None:
        pages.append(page)

    async def broken(page: Page, item: visual.ComputerAction) -> None:
        raise RuntimeError("private failure body")

    if failure == "browser":
        monkeypatch.setattr(visual, "execute", broken)
    provider = FailingProvider([action({"kind": "click", "x": 40, "y": 40})])
    path = tmp_path / failure

    async def run() -> None:
        task = asyncio.create_task(
            visual.run_visual(
                provider, "test", app[0], path, ready=ready, provider_timeout=0.2
            )
        )
        if failure == "cancel":
            await asyncio.wait_for(entered.wait(), 10)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await asyncio.wait_for(task, 10)
        else:
            result = await asyncio.wait_for(task, 10)
            assert (
                result["stop_reason"]
                == {
                    "provider": "provider_error",
                    "browser": "browser_error",
                    "timeout": "timeout",
                }[failure]
            )

    # Every failure records a sanitized terminal summary and closes the browser page.
    asyncio.run(run())
    summary, _ = evidence(path)
    assert (
        summary["stop_reason"]
        == {
            "provider": "provider_error",
            "browser": "browser_error",
            "timeout": "timeout",
            "cancel": "cancelled",
        }[failure]
    )
    assert "private failure body" not in (path / "summary.json").read_text()
    assert pages[0].is_closed()
    assert urlopen(app[0], timeout=2).status == 200


def test_wrong_origin_stops_following_actions(
    app: tuple[str, list[str]], tmp_path: Path
) -> None:
    # The localhost link changes origin from 127.0.0.1 and must not be requested.
    provider = ScriptedProvider(
        [
            action({"kind": "click", "x": 40, "y": 168}),
            action({"kind": "type", "text": "must not execute"}),
        ]
    )
    path = tmp_path / "origin"
    result = asyncio.run(visual.run_visual(provider, "test", app[0], path))
    assert result["stop_reason"] == "origin_violation"
    assert len(provider.seen) == 1
    assert app[1] == []
    assert "/escape" not in json.loads((tmp_path / "server-requests.json").read_text())
    evidence(path)


def test_uncertain_submit_is_not_replayed(
    app: tuple[str, list[str]], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Raise after the submit executes to ensure an uncertain action is never replayed.
    original = visual.execute
    count = 0

    async def uncertain(page: Page, item: visual.ComputerAction) -> None:
        nonlocal count
        await original(page, item)
        if isinstance(item, visual.Press):
            count += 1
            await page.wait_for_timeout(100)
            raise TimeoutError("unknown outcome")

    monkeypatch.setattr(visual, "execute", uncertain)
    provider = ScriptedProvider(
        [
            action({"kind": "click", "x": 80, "y": 40}),
            action({"kind": "type", "text": "once"}),
            action({"kind": "press", "key": "Enter"}),
            action({"kind": "press", "key": "Enter"}),
        ]
    )
    path = tmp_path / "uncertain"
    result = asyncio.run(visual.run_visual(provider, "test", app[0], path))
    assert result["stop_reason"] == "timeout"
    assert count == 1 and len(provider.seen) == 3
    assert app[1] == ["once"]
    _, rows = evidence(path)
    decisions = [r for r in rows if r["event"] == "decision"]
    assert decisions[-1]["execution"]["status"] == "unknown"


@pytest.mark.parametrize("cancel_at", ["final_image", "context_close"])
def test_cancellation_during_finalization_is_bounded(
    app: tuple[str, list[str]],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    cancel_at: str,
) -> None:
    from playwright.async_api import BrowserContext

    # Pause either final screenshot or context close to exercise repeated cancellation.
    entered = asyncio.Event()
    release = asyncio.Event()
    original_screenshot = Page.screenshot
    original_close = BrowserContext.close
    screenshots = 0
    pages: list[Page] = []

    async def ready(page: Page) -> None:
        pages.append(page)

    async def screenshot(page: Page, **kwargs: Any) -> bytes:
        nonlocal screenshots
        screenshots += 1
        if cancel_at == "final_image" and screenshots == 3:
            entered.set()
            await release.wait()
        return await original_screenshot(page, **kwargs)

    async def close(context: BrowserContext, **kwargs: Any) -> None:
        if cancel_at == "context_close":
            entered.set()
            await release.wait()
        await original_close(context, **kwargs)

    monkeypatch.setattr(Page, "screenshot", screenshot)
    monkeypatch.setattr(BrowserContext, "close", close)
    path = tmp_path / "finalize-cancel"

    async def run() -> None:
        task = asyncio.create_task(
            visual.run_visual(
                ScriptedProvider([action({"kind": "done"})]),
                "test",
                app[0],
                path,
                ready=ready,
            )
        )
        await asyncio.wait_for(entered.wait(), 10)
        task.cancel()
        await asyncio.sleep(0)
        task.cancel()  # repeated stop requests cannot cancel the owned finalizer
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(task, 10)

    asyncio.run(run())
    summary, rows = evidence(path)
    assert summary["stop_reason"] == "cancelled"
    assert rows[-1]["summary"] == summary
    assert pages[0].is_closed()
    assert urlopen(app[0], timeout=2).status == 200


def test_cleanup_failure_does_not_replace_provider_error(
    app: tuple[str, list[str]], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from playwright.async_api import BrowserContext

    # A cleanup error must be recorded separately without leaking either error body.
    pages: list[Page] = []

    async def ready(page: Page) -> None:
        pages.append(page)

    async def close(context: BrowserContext, **kwargs: Any) -> None:
        raise RuntimeError("must not persist this body")

    class BrokenProvider:
        async def complete(
            self, messages: list[Message], tools: list[Message]
        ) -> Message:
            raise ValueError("private provider detail")

    monkeypatch.setattr(BrowserContext, "close", close)
    path = tmp_path / "cleanup-failure"
    summary = asyncio.run(
        visual.run_visual(BrokenProvider(), "test", app[0], path, ready=ready)
    )
    assert summary["stop_reason"] == "provider_error"
    assert summary["error"]["type"] == "ValueError"
    assert summary["cleanup_errors"] == [
        {"resource": "context", "type": "RuntimeError"}
    ]
    assert pages[0].is_closed()  # browser.close still runs
    persisted = (path / "trajectory.jsonl").read_text()
    assert "private provider detail" not in persisted
    assert "must not persist this body" not in persisted
    assert json.loads(persisted.splitlines()[-1])["summary"]["cleanup_errors"]
    assert urlopen(app[0], timeout=2).status == 200


def test_summary_write_failure_still_closes_resources(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    manager = MagicMock()
    playwright = manager.start.return_value = MagicMock()
    manager.start = AsyncMock(return_value=playwright)
    manager.__aexit__ = AsyncMock()
    browser = MagicMock(version="test")
    context = MagicMock()
    playwright.chromium.launch = AsyncMock(return_value=browser)
    browser.new_context = AsyncMock(return_value=context)
    context.route = AsyncMock(side_effect=RuntimeError("browser failure"))
    context.close = AsyncMock(side_effect=RuntimeError("cleanup failure"))
    browser.close = AsyncMock()
    monkeypatch.setattr(visual, "async_playwright", lambda: manager)

    def fail_write(*args: Any, **kwargs: Any) -> int:
        raise OSError("storage failure")

    monkeypatch.setattr(Path, "write_text", fail_write)
    with pytest.raises(OSError, match="storage failure"):
        asyncio.run(
            visual.run_visual(
                ScriptedProvider([]), "test", "http://localhost/", tmp_path / "run"
            )
        )
    context.close.assert_awaited_once()
    browser.close.assert_awaited_once()
    manager.__aexit__.assert_awaited_once()


def test_closed_browser_records_missing_final_evidence_honestly(
    app: tuple[str, list[str]], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # If the page disappears, report missing final evidence instead of inventing it.
    async def crash(page: Page, item: visual.ComputerAction) -> None:
        await page.close()
        raise RuntimeError("browser disappeared")

    monkeypatch.setattr(visual, "execute", crash)
    path = tmp_path / "browser-closed"
    summary = asyncio.run(
        visual.run_visual(
            ScriptedProvider([action({"kind": "click", "x": 20, "y": 20})]),
            "test",
            app[0],
            path,
        )
    )
    assert summary["stop_reason"] == "browser_error"
    assert summary["initial_observation_id"] is not None
    assert summary["final_observation_id"] is None
    assert summary["final_evidence_error"]
    rows = [
        json.loads(line)
        for line in (path / "trajectory.jsonl").read_text().splitlines()
    ]
    assert rows[-1]["event"] == "terminal"
    assert (
        next(row for row in rows if row["event"] == "decision")["execution"]["status"]
        == "unknown"
    )
    assert urlopen(app[0], timeout=2).status == 200


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com/",
        "http://192.168.1.1/",
        "file:///tmp/example",
        "http://user:secret@localhost/",
        "http://localhost/?token=secret",
        "http://localhost/#secret",
        "http://localhost:99999/",
    ],
)
def test_bad_url_rejected_before_creating_attempt(tmp_path: Path, url: str) -> None:
    # Reject unsafe or malformed targets before creating any attempt artifacts.
    path = tmp_path / "invalid-target"
    with pytest.raises(ValueError):
        asyncio.run(visual.run_visual(ScriptedProvider([]), "test", url, path))
    assert not path.exists()


def test_existing_attempt_is_never_overwritten(
    app: tuple[str, list[str]], tmp_path: Path
) -> None:
    # Existing artifacts belong to another attempt and must never be overwritten.
    path = tmp_path / "exists"
    path.mkdir()
    marker = path / "sentinel"
    marker.write_text("preserve")
    with pytest.raises(FileExistsError):
        asyncio.run(visual.run_visual(ScriptedProvider([]), "test", app[0], path))
    assert marker.read_text() == "preserve"
    assert list(path.iterdir()) == [marker]


def test_wait_scroll_and_literal_typing_executor() -> None:
    # Lightweight input fakes verify scrolling, literal text, and platform-specific keys.
    events: list[tuple[Any, ...]] = []

    class Mouse:
        async def move(self, x: int, y: int) -> None:
            events.append(("move", x, y))

        async def wheel(self, dx: int, dy: int) -> None:
            events.append(("wheel", dx, dy))

    class Keyboard:
        async def insert_text(self, text: str) -> None:
            events.append(("literal", text))

        async def press(self, key: str) -> None:
            events.append(("press", key))

    # Executor uses only these coordinate/key methods, never a DOM lookup.
    import sys
    from types import SimpleNamespace
    from typing import cast

    page = cast(Page, SimpleNamespace(mouse=Mouse(), keyboard=Keyboard()))

    async def run() -> None:
        await visual.execute(page, visual.Scroll(kind="scroll", x=5, y=6, delta_y=-720))
        await visual.execute(
            page, visual.Type(kind="type", text="{Enter}; alert('synthetic')")
        )
        await visual.execute(page, visual.Press(kind="press", key="ControlOrMeta+A"))
        await visual.execute(page, visual.Wait(kind="wait", ms=0))

    asyncio.run(run())
    assert events == [
        ("move", 5, 6),
        ("wheel", 0, -720),
        ("literal", "{Enter}; alert('synthetic')"),
        ("press", "Meta+A" if sys.platform == "darwin" else "Control+A"),
    ]


def test_total_deadline_limits_provider_wait(
    app: tuple[str, list[str]], tmp_path: Path
) -> None:
    # The total deadline must override a longer individual provider timeout.
    import time

    class SlowProvider:
        async def complete(
            self, messages: list[Message], tools: list[Message]
        ) -> Message:
            await asyncio.sleep(60)
            raise AssertionError("unreachable")

    start = time.monotonic()
    path = tmp_path / "total-deadline"
    result = asyncio.run(
        visual.run_visual(
            SlowProvider(), "test", app[0], path, timeout=2, provider_timeout=30
        )
    )
    assert time.monotonic() - start < 7
    assert result["stop_reason"] == "timeout"
    summary, _ = evidence(path)
    assert summary["grade"] is None and summary["cost_usd"] is None


@pytest.mark.parametrize(
    "message",
    [
        None,
        [],
        "plain",
        {"role": "user"},
        {"role": "assistant", "tool_calls": None},
        {"role": "assistant", "content": {"unrepresentable": object()}},
    ],
)
def test_unrepresentable_message_terminates_cleanly(
    app: tuple[str, list[str]], tmp_path: Path, message: Any
) -> None:
    # Unrepresentable provider replies produce evidence without dispatching an action.
    provider = ScriptedProvider([message])
    path = tmp_path / "bad-message"
    result = asyncio.run(visual.run_visual(provider, "test", app[0], path))
    assert result["stop_reason"] == "protocol_error"
    _, rows = evidence(path)
    step = next(row for row in rows if row["event"] == "decision")
    assert step["execution"]["status"] == "not_dispatched"
    assert step["reply"]
    assert app[1] == []


@pytest.mark.parametrize(
    "usage", [None, {}, {"cost": 0, "prompt_tokens": 1}, {"cost": 0.125}]
)
def test_supplied_usage_and_unknown_cost(
    app: tuple[str, list[str]], tmp_path: Path, usage: Message | None
) -> None:
    # Ignore prior-attempt usage and preserve only the current call's reported cost.
    class MeteredProvider(ScriptedProvider):
        model = "synthetic-model"

        def __init__(self) -> None:
            super().__init__([action({"kind": "done"})])
            self.calls: list[Message] = [
                {"provider": "earlier-attempt", "usage": {"cost": 99}}
            ]

        @override
        async def complete(
            self, messages: list[Message], tools: list[Message]
        ) -> Message:
            assert tools == visual.TOOLS
            assert len(tools) == 1 and tools[0]["function"]["name"] == "computer_action"
            self.calls.append({"provider": "synthetic-provider", "usage": usage})
            return await super().complete(messages, tools)

    path = tmp_path / "usage"
    result = asyncio.run(visual.run_visual(MeteredProvider(), "test", app[0], path))
    summary, rows = evidence(path)
    assert result["grade"] is None
    assert summary["cost_usd"] == (usage.get("cost") if usage is not None else None)
    step = next(row for row in rows if row["event"] == "decision")
    assert step["model"] == "synthetic-model"
    assert step["provider_call"] == {
        "provider": "synthetic-provider",
        "usage": usage or None,
    }
