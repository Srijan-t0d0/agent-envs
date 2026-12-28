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
from harness.sandbox import Sandbox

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
    target = "owned-loopback-ui-v1"  # Runtime target identifier.

    # Validate configuration and record resource intent.
    def __init__(
        self,
        image: str,  # Immutable worker image ID.
        backend: str,  # Trusted host loopback URL.
        prefix: str,  # Unique rollout resource prefix.
        *,
        postgres_host: str = "172.17.0.1",  # Database isolation probe address.
        postgres_port: int = 5432,  # Database isolation probe port.
        journal: Path | None = None,  # Resource recovery journal path.
    ) -> None:
        super().__init__(image)
        if not re.fullmatch(r"rollout-[0-9a-f]{32}-code", prefix):
            raise ValueError("Invalid rollout code resource prefix")
        if (
            not isinstance(postgres_host, str)
            or not postgres_host
            or type(postgres_port) is not int
            or not 1 <= postgres_port <= 65535
        ):
            raise ValueError("Invalid Postgres address")
        parsed = urlsplit(backend)  # Parsed trusted backend address.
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
        self.backend = backend.rstrip("/")  # Normalized relay destination.
        self.backend_port = parsed.port  # Host isolation probe port.
        self.postgres_host = postgres_host  # Forbidden database probe address.
        self.postgres_port = postgres_port  # Forbidden database probe port.
        self.prefix = prefix  # Shared resource ownership prefix.
        # Per-attempt isolated Docker daemon.
        self.sandbox = Sandbox(
            prefix,
            image,
            journal=journal.with_name("code-sandbox.json") if journal else None,
        )
        self.app = f"{prefix}-gateway"  # Trusted UI gateway container name.
        self.worker = f"{prefix}-worker"  # Untrusted code container name.
        self.capture = f"{prefix}-capture"  # Independent screenshot container name.
        self.canary = f"{prefix}-canary"  # Forbidden bridge service container name.
        self.peer = f"{prefix}-peer"  # Canary health checker container name.
        # Attached gateway transport process.
        self.relay_process: asyncio.subprocess.Process | None = None
        self.relay: asyncio.Task[None] | None = None  # Host HTTP forwarding task.
        # Bounded gateway diagnostics task.
        self.relay_stderr: asyncio.Task[bytes] | None = None
        self.journal = journal  # Resource recovery journal path.
        # Persisted resource ownership and lifecycle.
        self.intents: Message = {"prefix": prefix, "image": image, "resources": {}}
        if journal is not None:
            save(journal, self.intents)

    # Journal container intent and immutable identity.
    @override
    async def create(
        self,
        name: str,  # Owned container name.
        user: int,  # Container user and group ID.
        network: str,  # Docker network namespace selection.
        *command: str,  # Python entrypoint arguments.
        interactive: bool = False,  # Keep container input open.
    ) -> None:
        self.intents["resources"][name] = {"state": "creating", "id": None}
        if self.journal is not None:
            save(self.journal, self.intents)
        await super().create(name, user, network, *command, interactive=interactive)
        # Docker metadata containing immutable identity.
        details = json.loads(await self.docker_command("inspect", name))[0]
        self.intents["resources"][name] = {"state": "created", "id": details["Id"]}
        if self.journal is not None:
            save(self.journal, self.intents)

    # Start runtime and verify network isolation.
    @override
    async def start(self) -> Message:
        initial = await super().start()  # Validated worker startup response.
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
            # Canary network metadata.
            bridge = json.loads(await self.docker_command("inspect", self.canary))[0][
                "NetworkSettings"
            ]["Networks"]["bridge"]
            # Canary and sandbox gateway addresses.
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
            # Actual worker connectivity test results.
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

    # Start gateway and attach trusted relay.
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
        # Gateway readiness announcement.
        initial = await self.relay_process.stdout.readline()
        if json.loads(initial) != {"ready": "http://127.0.0.1:8080/"}:
            raise IsolationError("Gateway readiness failed")
        self.relay = asyncio.create_task(self.forward())
        return "http://127.0.0.1:8080/"

    # Relay bounded requests to trusted backend.
    async def forward(self) -> None:
        assert self.relay_process is not None
        process = self.relay_process  # Attached gateway transport.
        assert process.stdout is not None and process.stdin is not None
        async with httpx.AsyncClient(
            trust_env=False, follow_redirects=False, timeout=5
        ) as client:  # HTTP client ignoring ambient proxy settings.
            # Encoded gateway request lines.
            while raw := await process.stdout.readline():
                if len(raw) > 128 * 1024:
                    raise IsolationError("Gateway request quota exceeded")
                request = json.loads(raw)  # Decoded gateway request envelope.
                path = request["path"]  # Backend-relative request path.
                if (
                    not isinstance(path, str)
                    or not path.startswith("/")
                    or path.startswith("//")
                    or "\\" in path
                    or any(ord(char) < 32 for char in path)
                    or request["method"] not in {"GET", "POST"}
                ):
                    raise IsolationError("Invalid gateway request")
                # Validated binary request payload.
                body = base64.b64decode(request["body"], validate=True)
                if len(body) > 65536:
                    raise IsolationError("Gateway body quota exceeded")
                headers = {}  # Explicitly forwarded HTTP headers.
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
                ) as response:  # Trusted backend HTTP response.
                    chunks = bytearray()  # Bounded response body buffer.
                    # Response body fragments.
                    async for chunk in response.aiter_bytes():
                        chunks.extend(chunk)
                        if len(chunks) > 2 * 1024 * 1024:
                            raise IsolationError("Gateway response quota exceeded")
                    result = {  # Response envelope returned to gateway.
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

    # Clean resources, relay, and recovery journal.
    @override
    async def close(self) -> list[Message]:
        errors = await super().close()  # Accumulated cleanup failures.
        if self.relay is not None:
            self.relay.cancel()
            # Relay completion or cancellation outcome.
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
            # Journaled container names and lifecycles.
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
