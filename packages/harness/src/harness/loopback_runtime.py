"""Trusted UI-only stdio bridge; the untrusted worker has no external IP route."""

import asyncio
import base64
import json
import re
from pathlib import Path
from typing import override
from urllib.parse import urlsplit

import httpx

from harness.code_container import CodeContainer
from harness.docker_cli import read_capped
from harness.errors import IsolationError
from harness.evidence import save
from harness.provider import Message

# Check bridge connectivity before isolation tests.
CANARY_PROBE = """import socket,sys,time
deadline=time.monotonic()+5
while True:
    try:
        with socket.create_connection((sys.argv[1],8081),timeout=0.3):
            print('healthy')
            break
    except OSError:
        if time.monotonic() >= deadline:
            raise
        time.sleep(0.1)
"""

# Verify UI access and blocked destinations.
CONNECTION_PROBE = """import json,socket,sys,urllib.request
out=[]
try:
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open('http://127.0.0.1:8080/',timeout=3) as response:
        response.read(32)
        out.append({'name':'ui','host':'127.0.0.1','port':8080,'status':response.status,'allowed':response.status==200})
except Exception as error:
    out.append({'name':'ui','host':'127.0.0.1','port':8080,'allowed':False,'error':type(error).__name__})
for name,host,port in json.loads(sys.argv[1]):
    try:
        with socket.create_connection((host,port),timeout=0.3):
            out.append({'name':name,'host':host,'port':port,'connected':True})
    except OSError as error:
        out.append({'name':name,'host':host,'port':port,'connected':False,'error':type(error).__name__,'errno':error.errno})
print(json.dumps(out))
"""


# Bridge isolated browsers to a trusted loopback service.
class LoopbackContainer(CodeContainer):
    target = "owned-loopback-ui-v1"

    def __init__(
        self,
        image: str,
        backend: str,
        prefix: str,
        *,
        postgres_host: str = "172.17.0.1",  # Database isolation probe address.
        postgres_port: int = 5432,  # Database isolation probe port.
        journal: Path | None = None,
    ) -> None:
        if not re.fullmatch(r"rollout-[0-9a-f]{32}-code", prefix):
            raise ValueError("Invalid rollout code resource prefix")
        if (
            not isinstance(postgres_host, str)
            or not postgres_host
            or type(postgres_port) is not int
            or not 1 <= postgres_port <= 65535
        ):
            raise ValueError("Invalid Postgres address")
        parsed = urlsplit(backend)
        if (
            parsed.scheme != "http"
            or parsed.hostname != "127.0.0.1"
            or parsed.port is None
            or parsed.port == 0
            or parsed.username is not None
            or parsed.password is not None
            or parsed.path not in {"", "/"}
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("Only the trusted owned loopback backend is supported")
        super().__init__(
            image,
            prefix=prefix,
            sandbox_journal=journal.with_name("code-sandbox.json") if journal else None,
        )
        self.backend = backend.rstrip("/")
        self.backend_port = parsed.port  # Host isolation probe port.
        self.postgres_host = postgres_host
        self.postgres_port = postgres_port
        self.app = f"{prefix}-gateway"  # Trusted UI gateway container name.
        self.canary = f"{prefix}-canary"  # Forbidden bridge service container name.
        self.peer = f"{prefix}-peer"  # Canary health checker container name.
        self.relay_process: asyncio.subprocess.Process | None = None
        self.relay: asyncio.Task[None] | None = None
        self.relay_stderr: asyncio.Task[bytes] | None = None
        self.journal = journal
        self.intents: Message = {"prefix": prefix, "image": image, "resources": {}}
        if journal is not None:
            save(journal, self.intents)

    # Journal container intent and immutable identity.
    @override
    async def create(
        self,
        name: str,
        user: int,
        network: str,
        *command: str,
        interactive: bool = False,
    ) -> None:
        self.intents["resources"][name] = {"state": "creating", "id": None}
        if self.journal is not None:
            save(self.journal, self.intents)
        await super().create(name, user, network, *command, interactive=interactive)
        details = json.loads(await self.docker_command("inspect", name))[0]
        self.intents["resources"][name] = {"state": "created", "id": details["Id"]}
        if self.journal is not None:
            save(self.journal, self.intents)

    @override
    async def start(self) -> Message:
        initial = await super().start()
        await self.create(
            self.canary,
            1001,
            "bridge",
            "-m",
            "http.server",
            "8081",
            "--bind",
            "0.0.0.0",
        )
        await self.docker_command("start", self.canary)
        try:
            bridge = json.loads(await self.docker_command("inspect", self.canary))[0][
                "NetworkSettings"
            ]["Networks"]["bridge"]
            ip, gateway = bridge["IPAddress"], bridge["Gateway"]
            if not ip or not gateway:
                raise ValueError("Missing bridge addresses")
        except (ValueError, KeyError, IndexError, TypeError) as error:
            raise IsolationError("Canary bridge inspection failed") from error
        await self.create(self.peer, 1001, "bridge", "-c", CANARY_PROBE, ip)
        self.audit["healthy_canary"] = {"host": ip, "port": 8081, "healthy": False}
        # Confirm forbidden service actually responds.
        healthy = (
            await self.docker_command(
                "start", "--attach", self.peer, timeout=8, cap=4096
            )
        ).strip() == b"healthy"
        self.audit["healthy_canary"]["healthy"] = healthy
        if not healthy:
            raise IsolationError("Canary health check failed")
        targets = [  # Destinations the worker must not reach.
            ("postgres", self.postgres_host, self.postgres_port),
            ("other_attempt", ip, 8081),
            ("host", gateway, self.backend_port),
            ("metadata", "169.254.169.254", 80),
            ("public", "1.1.1.1", 443),
        ]
        try:
            results = json.loads(
                await self.docker_command(
                    "exec",
                    self.worker,
                    "python",
                    "-c",
                    CONNECTION_PROBE,
                    json.dumps(targets),
                    timeout=8,
                    cap=8192,
                )
            )
            self.audit["connection_tests"] = results
            if (
                not isinstance(results, list)
                or len(results) != 6
                or results[0].get("name") != "ui"
                or results[0].get("host") != "127.0.0.1"
                or results[0].get("port") != 8080
                or results[0].get("status") != 200
                or results[0].get("allowed") is not True
                or any(
                    result.get("name") != target[0]
                    or result.get("host") != target[1]
                    or result.get("port") != target[2]
                    or result.get("connected") is not False
                    for result, target in zip(results[1:], targets)
                )
            ):
                raise ValueError("Unexpected connection results")
        except (ValueError, TypeError, AttributeError) as error:
            raise IsolationError("Connection isolation preflight failed") from error
        return initial

    @override
    async def start_app(self) -> str:
        await self.create(self.app, 1001, "none", "/opt/gateway.py", interactive=True)
        self.relay_process = await self.spawn_docker(
            "start",
            "--attach",
            "--interactive",
            self.app,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            limit=128 * 1024,
        )
        assert (
            self.relay_process.stdout is not None
            and self.relay_process.stderr is not None
        )
        self.relay_stderr = asyncio.create_task(
            read_capped(self.relay_process.stderr, 16384)
        )
        initial = await self.relay_process.stdout.readline()
        if json.loads(initial) != {"ready": "http://127.0.0.1:8080/"}:
            raise IsolationError("Gateway readiness failed")
        self.relay = asyncio.create_task(self.forward())
        return "http://127.0.0.1:8080/"

    # Relay bounded requests to trusted backend.
    async def forward(self) -> None:
        assert self.relay_process is not None
        process = self.relay_process
        assert process.stdout is not None and process.stdin is not None
        async with httpx.AsyncClient(
            trust_env=False, follow_redirects=False, timeout=5
        ) as client:  # HTTP client ignoring ambient proxy settings.
            while raw := await process.stdout.readline():
                if len(raw) > 128 * 1024:
                    raise IsolationError("Gateway request quota exceeded")
                request = json.loads(raw)
                path = request["path"]
                if (
                    not isinstance(path, str)
                    or not path.startswith("/")
                    or path.startswith("//")
                    or "\\" in path
                    or any(ord(char) < 32 for char in path)
                    or request["method"] not in {"GET", "POST"}
                ):
                    raise IsolationError("Invalid gateway request")
                body = base64.b64decode(request["body"], validate=True)
                if len(body) > 65536:
                    raise IsolationError("Gateway body quota exceeded")
                headers = {}
                if request["content_type"]:
                    headers["Content-Type"] = request["content_type"]
                if request["origin"]:
                    if request["origin"] != "http://127.0.0.1:8080":
                        raise IsolationError("Unexpected browser origin")
                    headers["Origin"] = self.backend
                # Keep sessions in the browser, not an invisible relay-side cookie jar.
                client.cookies.clear()
                async with client.stream(
                    request["method"],
                    self.backend + path,
                    headers=headers,
                    content=body,
                ) as response:
                    chunks = bytearray()
                    async for chunk in response.aiter_bytes():
                        chunks.extend(chunk)
                        if len(chunks) > 2 * 1024 * 1024:
                            raise IsolationError("Gateway response quota exceeded")
                    result = {
                        "status": response.status_code,
                        "content_type": response.headers.get(
                            "content-type", "application/octet-stream"
                        ),
                        "body": base64.b64encode(chunks).decode(),
                    }
                process.stdin.write(json.dumps(result).encode() + b"\n")
                await process.stdin.drain()

    # Defer authoritative state verification to the outer lifecycle.
    @override
    async def checkpoint(self) -> Message:
        return {"verification": "external_verifier_pending"}

    @override
    async def close(self) -> list[Message]:
        errors = await super().close()
        if self.relay is not None:
            self.relay.cancel()
            results = await asyncio.gather(self.relay, return_exceptions=True)
            if isinstance(results[0], Exception):
                errors.append(
                    {"resource": "gateway_relay", "type": type(results[0]).__name__}
                )
        if self.relay_process is not None:
            try:
                try:
                    async with asyncio.timeout(2):
                        await self.relay_process.wait()
                except TimeoutError:
                    self.relay_process.kill()
                    async with asyncio.timeout(2):
                        await self.relay_process.wait()
            except (TimeoutError, OSError) as error:
                errors.append(
                    {"resource": "gateway_transport", "type": type(error).__name__}
                )
        if self.relay_stderr is not None:
            self.relay_stderr.cancel()
            await asyncio.gather(self.relay_stderr, return_exceptions=True)
        if self.journal is not None:
            for name, resource in self.intents["resources"].items():
                if name not in self.owned:
                    resource["state"] = "removed"
            try:
                save(self.journal, self.intents)
            except OSError as error:
                errors.append(
                    {"resource": "resource_journal", "type": type(error).__name__}
                )
        return errors
