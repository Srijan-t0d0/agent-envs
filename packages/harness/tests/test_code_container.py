import asyncio
import base64
import json
import os
import struct
import uuid
import zlib
from typing import Any, override

import pytest

from harness.code_container import (
    MAX_IMAGE,
    MEMORY,
    CodeContainer,
    png_bytes,
    validate_response,
)
from harness.docker_cli import MAX_TEXT, docker_command
from harness.errors import (
    IsolationError,
    WorkerError,
    WorkerOutputError,
    WorkerProtocolError,
)

# Container integration tests require an explicitly supplied local immutable image.
IMAGE = os.environ.get("HARNESS_BROWSER_CODE_IMAGE")
integration = pytest.mark.skipif(
    not bool(IMAGE),
    reason="set HARNESS_BROWSER_CODE_IMAGE to an immutable local image ID",
)


def chunk(kind: bytes, body: bytes) -> bytes:
    # Construct valid PNG chunks so tests can isolate individual validation failures.
    return (
        struct.pack(">I", len(body))
        + kind
        + body
        + struct.pack(">I", zlib.crc32(kind + body))
    )


def png(width: int = 1280, height: int = 720, pixels: bytes | None = None) -> bytes:
    # Build a screenshot-shaped PNG with optional malformed dimensions or pixels.
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    raw = pixels if pixels is not None else (b"\0" * (1280 * 3 + 1)) * 720
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


def encoded(data: bytes) -> str:
    # Worker images travel as base64 strings in protocol responses.
    return base64.b64encode(data).decode("ascii")


def response(**changes: Any) -> dict[str, Any]:
    # Start from a valid worker response and override only the field under test.
    result: dict[str, Any] = {
        "id": 7,
        "status": "returned",
        "stdout": "",
        "stderr": "",
        "images": [],
        "error": None,
        "partial": False,
        "background_tasks": False,
    }
    result.update(changes)
    return result


def test_png_validation() -> None:
    # Reject malformed, oversized, or wrongly sized screenshots from untrusted workers.
    valid = png()
    assert png_bytes(encoded(valid)) == valid
    invalid = [
        "../etc/passwd",
        "not base64!",
        encoded(b"not png"),
        encoded(valid[:-1]),
        encoded(valid + b"extra"),
        encoded(png(width=1)),
        encoded(png(pixels=b"\0" * (720 * (1280 * 3 + 1) + 1))),
        encoded(png(pixels=b"\5" + b"\0" * (720 * (1280 * 3 + 1) - 1))),
        encoded(b"x" * (MAX_IMAGE + 1)),
    ]
    for image in invalid:
        with pytest.raises(WorkerProtocolError):
            png_bytes(image)
    # Bound metadata decoding too, not only the IDAT pixel stream.
    for kind in (b"zTXt", b"iCCP", b"iTXt"):
        ancillary = chunk(kind, b"profile\0\0" + zlib.compress(b"x" * 10_000_000))
        bomb = valid[:33] + ancillary + valid[33:]
        assert len(bomb) < MAX_IMAGE
        with pytest.raises(WorkerProtocolError):
            png_bytes(encoded(bomb))


@pytest.mark.parametrize(
    "changes",
    [
        {"id": 8},
        {"id": True},
        {"status": "ready"},
        {"status": "success"},
        {"stdout": "x" * (MAX_TEXT + 1)},
        {"stderr": "x" * (MAX_TEXT + 1)},
        {"images": ["", "", ""]},
        {"images": [1]},
        {"partial": 0},
        {"background_tasks": 0},
        {"error": 1},
        {"grade": 1},
        {"success": True},
    ],
)
def test_response_rejects_untrusted_fields(changes: dict[str, Any]) -> None:
    # Worker replies cannot add authority-bearing fields or violate type and size limits.
    with pytest.raises(WorkerProtocolError):
        validate_response(json.dumps(response(**changes)).encode(), 7)


def test_response_shapes() -> None:
    # Validate normal and startup frames separately, including duplicate JSON keys.
    good = response()
    assert validate_response(json.dumps(good).encode(), 7) == good
    for raw in (
        b"{",
        b"[]",
        b'{"id":7,"id":7}',
        b"\xff",
        json.dumps({k: v for k, v in good.items() if k != "id"}).encode(),
    ):
        with pytest.raises(WorkerProtocolError):
            validate_response(raw, 7)
    ready = {
        "id": 0,
        "status": "ready",
        "stdout": "",
        "stderr": "",
        "images": [encoded(png())],
        "browser": {"engine": "chromium", "version": "1"},
        "playwright": "1",
    }
    assert validate_response(json.dumps(ready).encode(), 0, initial=True) == ready
    ready["browser"] = {"engine": "firefox", "version": "1"}
    with pytest.raises(WorkerProtocolError):
        validate_response(json.dumps(ready).encode(), 0, initial=True)


def test_image_must_be_immutable() -> None:
    # Mutable tags cannot identify the audited execution image reliably.
    with pytest.raises(ValueError):
        CodeContainer("latest")


def test_trusted_hooks_and_loopback_validation(monkeypatch: pytest.MonkeyPatch) -> None:
    from harness import code_container

    calls: list[str] = []

    class Runtime(CodeContainer):
        @override
        async def start_app(self) -> str:
            calls.append("start_app")
            return "http://example.com:1234/"

        @override
        async def checkpoint(self) -> dict[str, Any]:
            calls.append("checkpoint")
            return {"verification": "external_sql_pending"}

    async def docker(*args: str, **kwargs: Any) -> bytes:
        if args[0] == "version":
            return b'{"Os":"linux"}'
        if args[0] == "inspect":
            return b'[{"Id":"app-id"}]'
        if args[:2] == ("start", "--attach"):
            return b'{"images":["image"],"browser":{},"playwright":"1"}'
        pytest.fail(f"unexpected Docker operation: {args}")

    async def create(self: CodeContainer, *args: Any, **kwargs: Any) -> None:
        calls.append("capture")

    async def start_sandbox() -> None:
        pass

    monkeypatch.setattr(code_container, "png_bytes", lambda image: b"png")
    monkeypatch.setattr(CodeContainer, "create", create)

    async def scenario() -> None:
        runtime = Runtime("sha256:" + "0" * 64)
        monkeypatch.setattr(runtime.sandbox, "start", start_sandbox)
        monkeypatch.setattr(runtime, "docker_command", docker)
        with pytest.raises(IsolationError, match="Invalid owned fixture target"):
            await runtime.start()
        assert calls == ["start_app"] and runtime.url is None
        runtime.url = "http://127.0.0.1:1234/"
        with pytest.raises(IsolationError):
            await runtime.final_state()
        assert calls == ["start_app"]
        runtime.worker_stopped = True
        state, image, _ = await runtime.final_state()
        assert state == {"verification": "external_sql_pending"} and image == b"png"
        assert calls == ["start_app", "checkpoint", "capture"]

    asyncio.run(scenario())


def test_transport_routes_and_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    from harness import docker_cli

    async def scenario() -> None:
        runtime = CodeContainer("sha256:" + "0" * 64)
        calls: list[tuple[Any, ...]] = []
        process = object()

        async def forbidden(*args: Any, **kwargs: Any) -> Any:
            pytest.fail("inner operation fell back to host Docker")

        async def command(*args: Any, **kwargs: Any) -> bytes:
            calls.append((args, kwargs))
            return b"sandbox"

        async def spawn(*args: Any, **kwargs: Any) -> Any:
            calls.append((args, kwargs))
            return process

        async def unavailable() -> None:
            raise IsolationError("sandbox unavailable")

        async def close() -> list[dict[str, str]]:
            return [{"resource": runtime.prefix, "type": "IsolationError"}]

        monkeypatch.setattr(docker_cli, "docker_command", forbidden)
        monkeypatch.setattr(runtime.sandbox, "command", command)
        monkeypatch.setattr(runtime.sandbox, "spawn", spawn)
        monkeypatch.setattr(runtime.sandbox, "start", unavailable)
        monkeypatch.setattr(runtime.sandbox, "close", close)
        assert (
            await runtime.docker_command("inspect", "item", timeout=4, cap=12)
            == b"sandbox"
        )
        assert await runtime.spawn_docker("start", stdin=None) is process
        assert calls == [
            (("inspect", "item"), {"timeout": 4, "cap": 12}),
            (("start",), {"stdin": None}),
        ]
        with pytest.raises(IsolationError, match="sandbox unavailable"):
            await runtime.start()
        assert len(calls) == 2
        assert await runtime.close() == [
            {"resource": runtime.prefix, "type": "IsolationError"}
        ]

    asyncio.run(scenario())


def test_owned_cleanup_verifies_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    async def scenario() -> None:
        runtime = CodeContainer("sha256:" + "0" * 64)
        ident = "a" * 64
        calls: list[tuple[str, ...]] = []
        objects: dict[str, dict[str, Any]] = {}

        async def docker(*args: str, **kwargs: Any) -> bytes:
            calls.append(args)
            if args[0] == "create":
                raise IsolationError("name collision")
            if args[0] == "inspect":
                if args[1] not in objects:
                    raise IsolationError("unknown or absent")
                return json.dumps([objects[args[1]]]).encode()
            if args[0] in {"rm", "kill"}:
                return b""
            pytest.fail(f"unexpected Docker operation: {args}")

        async def close_sandbox() -> list[Any]:
            return []

        monkeypatch.setattr(runtime, "docker_command", docker)
        monkeypatch.setattr(runtime.sandbox, "close", close_sandbox)
        with pytest.raises(IsolationError):
            await runtime.create(runtime.worker, 1000, "none", "worker")
        objects[runtime.worker] = {
            "Id": ident,
            "Name": "/" + runtime.worker,
            "Image": runtime.image,
            "Config": {"Labels": {"harness.attempt": "someone-else"}},
        }
        with pytest.raises(IsolationError):
            await runtime.stop_worker()
        stream = asyncio.StreamReader()
        stream.feed_data(b"x" * (MAX_TEXT + 1))
        stream.feed_eof()
        with pytest.raises(WorkerOutputError):
            await runtime.guard_stderr(stream)
        assert not runtime.worker_stopped and runtime.worker in runtime.owned
        assert not any(call[0] in {"rm", "kill"} for call in calls)

        objects[runtime.worker]["Config"]["Labels"]["harness.attempt"] = runtime.prefix
        for field, wrong in (("Name", "/other"), ("Image", "sha256:" + "1" * 64)):
            original = objects[runtime.worker][field]
            objects[runtime.worker][field] = wrong
            with pytest.raises(IsolationError):
                await runtime.stop_worker()
            objects[runtime.worker][field] = original
        assert not any(call[0] in {"rm", "kill"} for call in calls)
        runtime.created_ids[runtime.worker] = "b" * 64
        errors = await runtime.close()
        assert errors[0]["resource"] == runtime.worker and errors[0]["id"] == "b" * 64
        assert not any(call[0] in {"rm", "kill"} for call in calls)
        del runtime.created_ids[
            runtime.worker
        ]  # Interrupted create with matching identity.
        stream = asyncio.StreamReader()
        stream.feed_data(b"x" * (MAX_TEXT + 1))
        stream.feed_eof()
        with pytest.raises(WorkerOutputError):
            await runtime.guard_stderr(stream)
        assert ("kill", ident) in calls
        await runtime.stop_worker()
        assert runtime.worker_stopped and not runtime.owned
        assert ("rm", "--force", ident) in calls

        runtime.owned.extend([runtime.app, runtime.capture])
        objects[runtime.app] = {
            "Id": ident,
            "Name": "/" + runtime.app,
            "Image": runtime.image,
            "Config": {"Labels": {"harness.attempt": runtime.prefix}},
        }
        errors = await runtime.close()
        assert errors == [
            {"resource": runtime.capture, "id": None, "type": "IsolationError"}
        ]
        assert runtime.owned == [runtime.capture]
        assert calls.count(("rm", "--force", ident)) == 2

    asyncio.run(scenario())


def test_create_records_valid_id(monkeypatch: pytest.MonkeyPatch) -> None:
    async def scenario() -> None:
        runtime = CodeContainer("sha256:" + "0" * 64)
        output = b"a" * 64 + b"\n"

        async def docker(*args: str, **kwargs: Any) -> bytes:
            return output

        async def inspect(
            self: CodeContainer, name: str, user: int, network: str
        ) -> dict[str, Any]:
            return {}

        monkeypatch.setattr(runtime, "docker_command", docker)
        monkeypatch.setattr(CodeContainer, "inspect", inspect)
        await runtime.create(runtime.app, 1001, "none", "app")
        assert runtime.created_ids[runtime.app] == "a" * 64
        output = b"bad-id"
        with pytest.raises(IsolationError, match="Invalid Docker create ID"):
            await runtime.create(runtime.worker, 1000, "none", "worker")
        assert (
            runtime.worker in runtime.owned
            and runtime.worker not in runtime.created_ids
        )

    asyncio.run(scenario())


@integration
def test_isolation_and_independent_state(monkeypatch: pytest.MonkeyPatch) -> None:
    # Seed fake host secrets and prove containers cannot inherit or access them.
    monkeypatch.setenv("OPENROUTER_API_KEY", "synthetic-secret")
    monkeypatch.setenv("DATABASE_URL", "synthetic-database")

    async def run() -> None:
        assert IMAGE is not None
        one, two = CodeContainer(IMAGE), CodeContainer(IMAGE)
        prefix = "c4b-test-" + uuid.uuid4().hex
        listener, probe = prefix + "-listener", prefix + "-probe"
        owned: list[str] = []
        try:
            # A reachable bridge listener is a positive control for network isolation.
            owned.append(listener)
            await docker_command(
                "create",
                "--name",
                listener,
                "--label",
                f"harness.test={prefix}",
                "--network",
                "bridge",
                "--entrypoint",
                "python",
                IMAGE,
                "-m",
                "http.server",
                "18765",
                "--bind",
                "0.0.0.0",
            )
            await docker_command("start", listener)
            info = json.loads(await docker_command("inspect", listener))[0]
            bridge = info["NetworkSettings"]["Networks"]["bridge"]
            ip, gateway = bridge["IPAddress"], bridge["Gateway"]
            assert ip and gateway
            owned.append(probe)
            await docker_command(
                "create",
                "--name",
                probe,
                "--label",
                f"harness.test={prefix}",
                "--network",
                "bridge",
                "--entrypoint",
                "python",
                IMAGE,
                "-c",
                "import socket,sys; s=socket.create_connection((sys.argv[1],18765),timeout=2); "
                "s.sendall(b'GET / HTTP/1.0\\r\\nHost: fixture\\r\\n\\r\\n'); "
                "data=s.recv(128); s.close(); assert data.startswith(b'HTTP/1.0 200'), data; print('connected')",
                ip,
            )
            assert (
                await docker_command("start", "--attach", probe, timeout=10)
            ).strip() == b"connected"
            probe_info = json.loads(await docker_command("inspect", probe))[0]
            assert probe_info["State"]["ExitCode"] == 0
            # Inspect both isolated attempts and their resource/security restrictions.
            ready1 = await one.start()
            ready2 = await two.start()
            assert ready1["status"] == ready2["status"] == "ready"
            assert png_bytes(ready1["images"][0])
            for container in (one, two):
                for name, user in (
                    (container.app, "1001:1001"),
                    (container.worker, "1000:1000"),
                ):
                    item = json.loads(await container.docker_command("inspect", name))[
                        0
                    ]
                    host = item["HostConfig"]
                    assert item["Config"]["User"] == user and host["ReadonlyRootfs"]
                    assert (
                        not host["Privileged"]
                        and not host.get("Binds")
                        and not host.get("Devices")
                    )
                    assert (
                        host.get("PidMode") != "host" and host.get("IpcMode") != "host"
                    )
                    assert host["CapDrop"] == ["ALL"] and not host.get("CapAdd")
                    assert (
                        host["Memory"] == host["MemorySwap"] == MEMORY
                        and host["PidsLimit"] == 256
                    )
                    assert host["NanoCpus"] == 1_000_000_000
                    assert set(host["Tmpfs"]) == {"/tmp", "/work"}
                    assert all(m["Type"] == "tmpfs" for m in item.get("Mounts", []))
                    assert not any(
                        e.startswith(("OPENROUTER_API_KEY=", "DATABASE_URL="))
                        for e in item["Config"]["Env"]
                    )
                assert container.audit["app"]["network_mode"] == "none"
                assert container.audit["worker"]["network_mode"].startswith(
                    "container:"
                )
            # A listener and successful probe in the other VM's bridge are a positive control.
            inner_listener, inner_probe = (
                prefix + "-inner-listener",
                prefix + "-inner-probe",
            )
            await two.docker_command(
                "create",
                "--name",
                inner_listener,
                "--network",
                "bridge",
                "--entrypoint",
                "python",
                IMAGE,
                "-m",
                "http.server",
                "18765",
                "--bind",
                "0.0.0.0",
            )
            await two.docker_command("start", inner_listener)
            inner_info = json.loads(
                await two.docker_command("inspect", inner_listener)
            )[0]
            inner_ip = inner_info["NetworkSettings"]["Networks"]["bridge"]["IPAddress"]
            assert inner_ip
            await two.docker_command(
                "create",
                "--name",
                inner_probe,
                "--network",
                "bridge",
                "--entrypoint",
                "python",
                IMAGE,
                "-c",
                "import socket,sys; s=socket.create_connection((sys.argv[1],18765),timeout=2); "
                "s.sendall(b'GET / HTTP/1.0\\r\\nHost: fixture\\r\\n\\r\\n'); "
                "data=s.recv(128); s.close(); assert data.startswith(b'HTTP/1.0 200'), data; print('connected')",
                inner_ip,
            )
            assert (
                await two.docker_command("start", "--attach", inner_probe, timeout=10)
            ).strip() == b"connected"
            assert (
                json.loads(await two.docker_command("inspect", inner_probe))[0][
                    "State"
                ]["ExitCode"]
                == 0
            )
            # Probe restrictions from inside the untrusted worker as well as Docker metadata.
            code = f"""import errno, json, os, socket
from pathlib import Path
out = {{"uid": os.getuid(), "interfaces": socket.if_nameindex(), "route": Path('/proc/net/route').read_text(), "status": Path('/proc/self/status').read_text(), "secrets": [x in os.environ for x in ('OPENROUTER_API_KEY', 'DATABASE_URL')], "state": Path('/work/state.json').exists(), "host_home": Path('/Users').exists()}}
out['up_interfaces'] = [name for _, name in out['interfaces'] if int(Path('/sys/class/net', name, 'flags').read_text(), 16) & 1]
out['denied'] = []
for address, port in [({ip!r}, 18765), ({inner_ip!r}, 18765), ({gateway!r}, 18765), ('169.254.169.254', 80), ('1.1.1.1', 80)]:
    s = socket.socket(); s.settimeout(0.5)
    try:
        s.connect((address, port)); out['denied'].append(None)
    except OSError as exc:
        out['denied'].append(errno.errorcode.get(exc.errno, str(exc.errno)))
    finally:
        s.close()
try:
    Path('/opt/probe').write_text('x'); out['opt_write'] = True
except OSError:
    out['opt_write'] = False
Path('/work/probe').write_text('own scratch')
out['scratch'] = Path('/work/probe').read_text()
print(json.dumps(out))"""
            result = await asyncio.wait_for(one.execute(code), 10)
            assert result["status"] == "returned", result
            data = json.loads(result["stdout"])
            assert data["uid"] == 1000 and data["up_interfaces"] == ["lo"]
            assert len(data["route"].splitlines()) == 1
            assert "CapEff:\t0000000000000000" in data["status"]
            assert (
                data["secrets"] == [False, False]
                and not data["state"]
                and not data["host_home"]
            )
            assert data["denied"][0] == data["denied"][1] == "ENETUNREACH"
            assert all(
                error in {"ENETUNREACH", "ECONNREFUSED", "EHOSTUNREACH"}
                for error in data["denied"]
            )
            assert (await two.execute("print(await page.title())"))[
                "stdout"
            ].strip() == "Synthetic fixture"
            assert not data["opt_write"] and data["scratch"] == "own scratch"
            assert (
                await one.execute(
                    "await page.locator('#value').fill('first')\nawait page.locator('button').click()\nawait page.wait_for_timeout(200)"
                )
            )["status"] == "returned"
            # Trusted capture after worker shutdown must reflect independent app states.
            await asyncio.gather(one.stop_worker(), two.stop_worker())
            state1, image1, meta1 = await one.final_state()
            state2, _, _ = await two.final_state()
            assert state1["submissions"] == ["first"] and state2["submissions"] == []
            assert (
                image1.startswith(b"\x89PNG")
                and meta1["browser"]["engine"] == "chromium"
            )
        finally:
            failures = await asyncio.gather(one.close(), two.close())
            # Remove only resources labeled as owned by this test.
            for name in reversed(owned):
                try:
                    info = json.loads(await docker_command("inspect", name, timeout=3))[
                        0
                    ]
                except IsolationError:
                    continue
                assert info["Config"]["Labels"]["harness.test"] == prefix
                await docker_command("rm", "--force", name, timeout=10)
            assert all(not failure for failure in failures)

    asyncio.run(run())


@integration
def test_forged_return_does_not_change_fixture_state() -> None:
    # A forged worker frame cannot manufacture a submission in trusted capture.
    async def run() -> None:
        assert IMAGE is not None
        container = CodeContainer(IMAGE)
        try:
            await container.start()
            forged = response(id=1, stdout="success")
            code = f"import os\nos.write(1, {json.dumps(forged).encode()!r} + b'\\n')"
            reply = await asyncio.wait_for(container.execute(code), 10)
            assert reply["status"] == "returned" and reply["stdout"] == "success"
            await container.stop_worker()
            state, _, _ = await container.final_state()
            assert state["submissions"] == []
        finally:
            assert await container.close() == []

    asyncio.run(run())


@integration
def test_hung_worker_tree_removed() -> None:
    # A child repeatedly submitting proves worker shutdown removes the entire process tree.
    async def run() -> None:
        assert IMAGE is not None
        container = CodeContainer(IMAGE)
        try:
            await container.start()
            child = f"""import json,time,urllib.request
while True:
    request=urllib.request.Request({container.url!r}+'submit', data=json.dumps({{'value':'orphan-canary'}}).encode(), headers={{'Content-Type':'application/json'}})
    urllib.request.urlopen(request,timeout=1).close()
    time.sleep(0.1)
"""
            code = f"import subprocess,time\nsubprocess.Popen(['python','-c',{child!r}])\ntime.sleep(300)"
            task = asyncio.create_task(container.execute(code))
            async with asyncio.timeout(5):
                while True:
                    state = json.loads(
                        await container.docker_command(
                            "exec", container.app, "cat", "/work/state.json"
                        )
                    )
                    if state["submissions"]:
                        break
                    await asyncio.sleep(0.1)
            assert not task.done()
            await asyncio.wait_for(container.stop_worker(), 10)
            await asyncio.gather(task, return_exceptions=True)
            with pytest.raises(IsolationError):
                await container.docker_command("inspect", container.worker, timeout=3)
            # Let an already-received app request settle, then prove the child stopped.
            await asyncio.sleep(0.2)
            after = await container.docker_command(
                "exec", container.app, "cat", "/work/state.json"
            )
            await asyncio.sleep(0.4)
            assert (
                await container.docker_command(
                    "exec", container.app, "cat", "/work/state.json"
                )
                == after
            )
            assert 0 < len(json.loads(after)["submissions"]) < 100
        finally:
            assert await container.close() == []

    asyncio.run(run())


@integration
def test_fixture_unicode_quota_preserves_independent_capture() -> None:
    # Direct HTTP is an adversarial capacity probe here, not a compliant task trajectory.
    async def run() -> None:
        assert IMAGE is not None
        container = CodeContainer(IMAGE)
        try:
            await container.start()
            source = """import json, urllib.request, urllib.error
url = page.url + 'submit'
def submit(value, ascii=False):
    body = json.dumps({'value': value}, ensure_ascii=ascii).encode()
    request = urllib.request.Request(url, data=body, headers={'Content-Type':'application/json'})
    try:
        response = urllib.request.urlopen(request, timeout=2)
        status = response.status
        response.close()
        return status
    except urllib.error.HTTPError as error:
        error.close()
        return error.code
bad = submit(chr(0xd800), True)
value = chr(0x1f600) * 2000 + chr(0) * 2000
accepted = 0
for _ in range(100):
    status = submit(value)
    if status != 200:
        break
    accepted += 1
print(json.dumps({'bad_unicode':bad,'accepted':accepted,'quota':status}))
"""
            # Invalid Unicode and quota exhaustion must leave trusted capture available.
            result = await asyncio.wait_for(container.execute(source), 30)
            assert result["status"] == "returned", result
            observed = json.loads(result["stdout"])
            assert observed["bad_unicode"] == 400
            assert 0 < observed["accepted"] < 100 and observed["quota"] == 409
            await container.stop_worker()
            state, image, _ = await container.final_state()
            assert len(state["submissions"]) == observed["accepted"]
            assert len(json.dumps(state, ensure_ascii=False).encode()) <= 1024 * 1024
            assert image.startswith(b"\x89PNG")
        finally:
            assert await container.close() == []

    asyncio.run(run())


@integration
@pytest.mark.parametrize(
    "code",
    [
        "print('x' * 200000)",
        "import sys\nprint('x' * 200000, file=sys.stderr)",
        "import os\nos.write(1, b'not-json\\n')",
        "import os\nos.write(1, b'{}\\n')",
        'import os\nos.write(1, b\'{"id":999,"status":"returned"}\\n\')',
        'import os\nos.write(1, b\'{"id":1,"status":"returned","success":true}\\n\')',
        "import os\nos.write(1, b'x' * 13000000 + b'\\n')",
        "import os\nos.write(2, b'x' * 100000)",
    ],
)
def test_hostile_worker_output_is_bounded(code: str) -> None:
    # Malformed protocol frames and excessive output must be rejected or bounded.
    async def run() -> None:
        assert IMAGE is not None
        container = CodeContainer(IMAGE)
        try:
            await container.start()
            try:
                reply = await asyncio.wait_for(container.execute(code), 10)
                if reply["status"] == "returned":
                    # Separate Docker streams can race; the independent guard still kills it.
                    assert container.stderr is not None
                    with pytest.raises(WorkerOutputError):
                        await asyncio.wait_for(asyncio.shield(container.stderr), 5)
                    assert container.raw_output_error is not None
                else:
                    assert reply["status"] == "output_limit"
                assert (
                    len(reply["stdout"].encode()) <= MAX_TEXT
                    and len(reply["stderr"].encode()) <= MAX_TEXT
                )
            except WorkerError:
                pass
        finally:
            assert await container.close() == []

    asyncio.run(run())
