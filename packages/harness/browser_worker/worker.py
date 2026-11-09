"""Line-oriented Playwright worker for an isolated container."""

import ast
import asyncio
import base64
import contextlib
import inspect
import json
import os
import sys
import threading
import traceback
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

from playwright.async_api import (
    Browser,
    BrowserContext,
    Page,
    Playwright,
    async_playwright,
)

VERSION = "1.58.0"
LINE_LIMIT = 512 * 1024
CODE_LIMIT = 64 * 1024
TEXT_LIMIT = 16 * 1024
IMAGE_LIMIT = 4 * 1024 * 1024
RESPONSE_LIMIT = 12 * 1024 * 1024


# Signal output or input limits without sending unbounded data over IPC.
class LimitExceeded(Exception):
    pass


# Capture user stdout or stderr up to the protocol's byte limit.
class BoundedWriter:
    def __init__(self) -> None:
        self.data = bytearray()
        self.exceeded = False

    def write(self, text: str) -> int:
        encoded = str(text).encode("utf-8", "replace")
        remaining = TEXT_LIMIT - len(self.data)
        self.data.extend(encoded[:remaining])
        if len(encoded) > remaining:
            self.exceeded = True
            raise LimitExceeded("output limit exceeded")
        return len(text)

    def flush(self) -> None:
        pass

    def value(self) -> str:
        return self.data.decode("utf-8", "ignore")


# Snapshot child processes so execution cannot silently leave work behind.
def children() -> set[int]:
    result: set[int] = set()
    for path in Path("/proc/self/task").glob("*/children"):
        result.update(int(pid) for pid in path.read_text().split())
    return result


# Snapshot live threads for the same post-execution background-work check.
def thread_ids() -> set[int | None]:
    return {thread.ident for thread in threading.enumerate() if thread.is_alive()}


# Emit one bounded JSON line on the worker's protocol stream.
def send(response: dict[str, Any]) -> bool:
    encoded = (
        json.dumps(response, ensure_ascii=True, separators=(",", ":")).encode() + b"\n"
    )
    if len(encoded) > RESPONSE_LIMIT:
        return False
    sys.stdout.buffer.write(encoded)
    sys.stdout.buffer.flush()
    return True


# Create a consistent headless browser and clean up Playwright if setup fails.
async def start_browser() -> tuple[Playwright, Browser, BrowserContext, Page]:
    playwright = await async_playwright().start()
    try:
        browser = await playwright.chromium.launch(headless=True)
        context = await browser.new_context(
            viewport={"width": 1280, "height": 720},
            device_scale_factor=1,
            locale="en-US",
            timezone_id="UTC",
            color_scheme="light",
            reduced_motion="reduce",
        )
        page = await context.new_page()
        page.set_default_timeout(10_000)
        page.set_default_navigation_timeout(10_000)
        return playwright, browser, context, page
    except BaseException:
        await playwright.stop()
        raise


# Load the fixture and briefly allow its client-side state to settle.
async def navigate(page: Page, url: str) -> None:
    await page.goto(url, wait_until="domcontentloaded", timeout=10_000)
    await page.wait_for_timeout(100)


# Return a bounded viewport image for transport in JSON.
async def screenshot(page: Page) -> str:
    image = await page.screenshot(
        type="png", scale="css", full_page=False, timeout=10_000
    )
    if len(image) > IMAGE_LIMIT:
        raise LimitExceeded("screenshot limit exceeded")
    return base64.b64encode(image).decode("ascii")


# Capture an independent browser view in the separate final-state container.
async def run_capture(url: str) -> None:
    playwright, browser, context, page = await start_browser()
    try:
        await navigate(page, url)
        send(
            {
                "images": [await screenshot(page)],
                "browser": {"engine": "chromium", "version": browser.version},
                "playwright": VERSION,
            }
        )
    finally:
        await context.close()
        await browser.close()
        await playwright.stop()


# Keep the useful end of a traceback within the response text budget.
def bounded_traceback(exc: BaseException) -> str:
    return (
        "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
        .encode("utf-8", "replace")[-TEXT_LIMIT:]
        .decode("utf-8", "ignore")
    )


# Track tasks created during a turn while preserving any existing task factory.
def tracking_factory(
    previous: Callable[..., asyncio.Future[Any]] | None,
    created: list[asyncio.Future[Any]],
) -> Callable[..., asyncio.Future[Any]]:
    def track(
        loop: asyncio.AbstractEventLoop, coro: Any, **kwargs: Any
    ) -> asyncio.Future[Any]:
        task = (
            asyncio.Task(coro, loop=loop, **kwargs)
            if previous is None
            else previous(loop, coro, **kwargs)
        )
        created.append(task)
        return task

    return track


# Snapshot scheduled timers to detect callbacks left behind by user code.
def scheduled(loop: asyncio.AbstractEventLoop) -> set[asyncio.TimerHandle]:
    return set(cast(list[asyncio.TimerHandle], cast(Any, loop)._scheduled))


# Maintain one browser and Python namespace across bounded IPC turns.
async def serve() -> None:
    playwright: Playwright | None = None
    browser: Browser | None = None
    context: BrowserContext | None = None
    page: Page | None = None
    namespace: dict[str, Any] = {"__name__": "__main__"}
    try:
        while True:
            # Reject malformed or oversized requests by ending the worker session.
            line = await asyncio.to_thread(sys.stdin.buffer.readline, LINE_LIMIT + 1)
            if not line:
                break
            if len(line) > LINE_LIMIT or not line.endswith(b"\n"):
                break
            try:
                command = json.loads(line)
                if not isinstance(command, dict) or type(command.get("id")) is not int:
                    break
                ident, op = command["id"], command.get("op")
                # Initialize once and return browser metadata plus the initial view.
                if (
                    op == "init"
                    and page is None
                    and isinstance(command.get("url"), str)
                ):
                    playwright, browser, context, page = await start_browser()
                    await navigate(page, command["url"])
                    image = await screenshot(page)
                    namespace["page"] = page
                    if not send(
                        {
                            "id": ident,
                            "status": "ready",
                            "stdout": "",
                            "stderr": "",
                            "images": [image],
                            "browser": {
                                "engine": "chromium",
                                "version": browser.version,
                            },
                            "playwright": VERSION,
                        }
                    ):
                        break
                    continue
                if (
                    op != "execute"
                    or page is None
                    or not isinstance(command.get("code"), str)
                ):
                    break
                code = command["code"]
                stdout, stderr = BoundedWriter(), BoundedWriter()
                images: list[str] = []
                limited = False

                # Expose at most two explicit screenshots to each execution turn.
                async def observe(
                    *, _images: list[str] = images, _page: Page = page
                ) -> None:
                    nonlocal limited
                    if len(_images) >= 2:
                        limited = True
                        raise LimitExceeded("screenshot count exceeded")
                    try:
                        _images.append(await screenshot(_page))
                    except LimitExceeded:
                        limited = True
                        raise

                namespace["observe"] = observe
                # Compare background activity against the state before user code runs.
                baseline_tasks = set(asyncio.all_tasks())
                baseline_threads = thread_ids()
                baseline_children = children()
                loop = asyncio.get_running_loop()
                baseline_timers = scheduled(loop)
                previous_factory = loop.get_task_factory()
                created: list[asyncio.Future[Any]] = []
                status, error = "returned", None
                loop.set_task_factory(tracking_factory(previous_factory, created))
                try:
                    try:
                        if len(code.encode("utf-8")) > CODE_LIMIT:
                            raise LimitExceeded("code limit exceeded")
                        # Execute inside the container, retaining globals and allowing top-level await.
                        with (
                            contextlib.redirect_stdout(stdout),
                            contextlib.redirect_stderr(stderr),
                        ):
                            result = eval(
                                compile(
                                    code,
                                    "<execute>",
                                    "exec",
                                    flags=ast.PyCF_ALLOW_TOP_LEVEL_AWAIT,
                                ),
                                namespace,
                            )
                            if inspect.isawaitable(result):
                                await result
                    except LimitExceeded as exc:
                        limited = True
                        error = str(exc)
                    except BaseException as exc:  # noqa: BLE001 - user code can raise SystemExit
                        status = "exception"
                        error = bounded_traceback(exc)
                    await asyncio.sleep(0)
                finally:
                    loop.set_task_factory(previous_factory)
                # Detect unobserved task failures and work that outlives the turn.
                failed = [
                    task.exception()
                    for task in created
                    if task.done() and getattr(task, "_log_traceback", False)
                ]
                if failed:
                    error = (
                        bounded_traceback(failed[0]) if failed[0] is not None else error
                    )
                timers = {
                    handle
                    for handle in scheduled(loop) - baseline_timers
                    if not handle.cancelled()
                }
                tasks = {
                    task
                    for task in asyncio.all_tasks() - baseline_tasks
                    if not task.done()
                }
                for task in tasks:
                    task.cancel()
                background = bool(
                    tasks
                    or failed
                    or timers
                    or thread_ids() - baseline_threads
                    or children() - baseline_children
                )
                # Limit violations take precedence over background-work reporting.
                if limited or stdout.exceeded or stderr.exceeded:
                    status = "output_limit"
                    error = error or "output limit exceeded"
                elif background:
                    status = "background_tasks"
                response = {
                    "id": ident,
                    "status": status,
                    "stdout": stdout.value(),
                    "stderr": stderr.value(),
                    "images": images,
                    "error": error,
                    "partial": status != "returned",
                    "background_tasks": background,
                }
                # A surviving background task makes this worker unsafe to reuse.
                if not send(response):
                    response.update(
                        status="output_limit",
                        images=[],
                        error="response limit exceeded",
                        partial=True,
                    )
                    send(response)
                    if background:
                        os._exit(0)
                    break
                if background:
                    os._exit(0)
                if status == "output_limit":
                    break
            except Exception:  # noqa: BLE001 - malformed IPC or broken browser ends the worker
                break
    finally:
        # Close browser resources on normal EOF and protocol or browser failures.
        if context is not None:
            await context.close()
        if browser is not None:
            await browser.close()
        if playwright is not None:
            await playwright.stop()


# Capture mode is separate from the persistent interactive worker protocol.
if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "capture":
        asyncio.run(run_capture(sys.argv[2]))
    elif len(sys.argv) == 1:
        asyncio.run(serve())
    else:
        raise SystemExit("usage: worker.py [capture URL]")
