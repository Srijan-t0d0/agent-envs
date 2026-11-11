"""Owned worker containers inside a per-attempt Docker Sandbox microVM.

The host keeps orchestration and evidence. Generated Python and the inner Docker
resources run only in the sandbox's isolated daemon; worker output is untrusted.
"""

import asyncio
import base64
import json
import re
import struct
import uuid
import zlib
from typing import Any
from urllib.parse import urlsplit

from harness.browser_protocol import ProtocolError, strict_object
from harness.loop import Message

# Bound IPC, text, image and memory consumption before trusting any worker output.
MAX_REPLY = 12 * 1024 * 1024  # Maximum reply bytes.
MAX_TEXT = 16 * 1024  # Maximum text bytes.
MAX_IMAGE = 4 * 1024 * 1024  # Maximum image bytes.
MEMORY = 768 * 1024 * 1024  # Container memory limit.
# Unexpected environment names fail closed instead of forwarding ambient credentials/proxies.
ALLOWED_ENVIRONMENT = {  # Permitted environment names.
    "PATH",
    "LANG",
    "PYTHON_VERSION",
    "PYTHON_SHA256",
    "PLAYWRIGHT_BROWSERS_PATH",
    "PYTHONUNBUFFERED",
    "PYTHONDONTWRITEBYTECODE",
    "HOME",
    "GPG_KEY",
}
# Run this fixed probe inside the worker before model code: inspect actual kernel protections,
# network reachability prerequisites and cgroup limits, not just Docker's requested settings.
KERNEL_PROBE = """import errno,json,os,socket
from pathlib import Path
status=dict(line.split(':',1) for line in Path('/proc/self/status').read_text().splitlines() if ':' in line)
vsock_blocked=False
try:
    sock=socket.socket(getattr(socket,'AF_VSOCK',40),socket.SOCK_STREAM)
    sock.close()
except OSError as error:
    vsock_blocked=error.errno in (errno.EPERM,errno.EACCES,errno.EAFNOSUPPORT,errno.EPROTONOSUPPORT)
print(json.dumps({'uid':os.getuid(),'seccomp':status['Seccomp'].strip(),'no_new_privileges':status['NoNewPrivs'].strip(),'effective_caps':status['CapEff'].strip(),'up_interfaces':[name for _,name in socket.if_nameindex() if int(Path('/sys/class/net',name,'flags').read_text(),16)&1],'route_lines':len(Path('/proc/net/route').read_text().splitlines()),'vsock_blocked':vsock_blocked,'cgroup':{name:Path('/sys/fs/cgroup',name).read_text().strip() for name in ('memory.max','memory.swap.max','pids.max','cpu.max')}}))
"""


# Distinguish failed isolation from worker transport and output failures.
class IsolationError(Exception):
    pass


class WorkerError(Exception):
    pass


class WorkerProtocolError(WorkerError):
    pass


class WorkerOutputError(WorkerError):
    pass


# Read process output within byte limits.
async def read_capped(stream: asyncio.StreamReader, cap: int) -> bytes:
    result = bytearray()  # Accumulated output bytes.
    # Read bounded chunks.
    while chunk := await stream.read(min(65536, cap + 1 - len(result))):
        result.extend(chunk)
        if len(result) > cap:
            raise WorkerProtocolError("output limit exceeded")
    return bytes(result)


# Run Docker with bounded subprocess output.
async def docker_command(
    *args: str, timeout: float = 10, cap: int = MAX_REPLY
) -> bytes:
    """Bound both pipes and reap the trusted CLI, even on cancellation/overflow."""
    process = await asyncio.create_subprocess_exec(  # Trusted Docker CLI process.
        "docker",
        *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    assert process.stdout is not None and process.stderr is not None
    readers = [  # Concurrent bounded pipe readers.
        asyncio.create_task(read_capped(process.stdout, cap)),
        asyncio.create_task(read_capped(process.stderr, MAX_TEXT)),
    ]
    try:
        async with asyncio.timeout(timeout):
            output, _ = await asyncio.gather(*readers)  # Collect both streams.
            if await process.wait() != 0:
                raise IsolationError("Docker operation failed; diagnostics withheld")
            return output
    finally:
        for reader in readers:  # Cancel unfinished readers.
            if not reader.done():
                reader.cancel()
        await asyncio.gather(*readers, return_exceptions=True)
        if process.returncode is None:
            try:
                process.kill()
            except ProcessLookupError:
                pass
            async with asyncio.timeout(2):
                await process.wait()


# Validate PNG structure, not pixel truth.
def png_bytes(encoded: str) -> bytes:
    """Validate bounded PNG structure/decompression, not the truth of its pixels."""
    if len(encoded) > (MAX_IMAGE + 2) // 3 * 4:
        raise WorkerProtocolError("image limit")
    try:
        data = base64.b64decode(encoded, validate=True)  # Decode supplied image.
        if len(data) > MAX_IMAGE or data[:8] != b"\x89PNG\r\n\x1a\n":
            raise ValueError("PNG required")
        offset, pixels = 8, bytearray()  # Track chunks and pixels.
        header = False  # Header validation status.
        ended = False  # Terminal chunk status.
        channels = 0  # Color channels per pixel.
        # Accept only the expected viewport header, pixel chunks, and a clean end.
        while offset < len(data):
            if offset + 12 > len(data):
                raise ValueError("truncated PNG")
            size = struct.unpack_from(">I", data, offset)[0]  # Payload length.
            end = offset + 12 + size  # Chunk boundary.
            if end > len(data):
                raise ValueError("truncated PNG chunk")
            kind = data[offset + 4 : offset + 8]  # Chunk type.
            body = data[offset + 8 : offset + 8 + size]  # Chunk payload.
            # Stored checksum.
            crc = struct.unpack_from(">I", data, offset + 8 + size)[0]
            if zlib.crc32(kind + body) != crc:
                raise ValueError("PNG checksum")
            if not header:
                if kind != b"IHDR" or size != 13:
                    raise ValueError("PNG header")
                # Decode viewport header fields.
                width, height, depth, color, compression, filtering, interlace = (
                    struct.unpack(">IIBBBBB", body)
                )
                if (width, height, depth, compression, filtering, interlace) != (
                    1280,
                    720,
                    8,
                    0,
                    0,
                    0,
                ) or color not in {2, 6}:
                    raise ValueError("viewport PNG required")
                channels = 3 if color == 2 else 4  # RGB or RGBA channels.
                header = True  # Header validation succeeded.
            elif kind == b"IHDR":
                raise ValueError("duplicate PNG header")
            elif kind == b"IDAT":
                pixels.extend(body)
            elif kind == b"IEND":
                if size or end != len(data):
                    raise ValueError("PNG trailing data")
                ended = True  # Record terminal chunk.
            else:
                # Native viewport captures need no ancillary profiles/text; reject compressed bombs.
                raise ValueError("unsupported PNG chunk")
            offset = end  # Advance to next chunk.
        if not header or not ended:
            raise ValueError("incomplete PNG")
        # Cap decompression to the exact expected raster and validate row filters.
        expected = 720 * (1280 * channels + 1)  # Expected raster bytes.
        inflater = zlib.decompressobj()  # Pixel decompressor.
        raw = inflater.decompress(pixels, expected + 1)  # Decoded raster.
        if len(raw) != expected or not inflater.eof or inflater.unused_data:
            raise ValueError("invalid PNG pixels")
        stride = 1280 * channels + 1  # Bytes per filtered row.
        if any(raw[index] > 4 for index in range(0, len(raw), stride)):
            raise ValueError("PNG filter")
        return data
    except (ValueError, TypeError, struct.error, zlib.error) as error:
        raise WorkerProtocolError("invalid viewport PNG") from error


# Validate untrusted worker response envelopes.
def validate_response(raw: bytes, ident: int, *, initial: bool = False) -> Message:
    try:
        result = strict_object(raw.decode("utf-8"))  # Parsed worker response.
        common = {"id", "status", "stdout", "stderr", "images"}  # Shared fields.
        expected = common | (  # Phase-specific required fields.
            {"browser", "playwright"}
            if initial
            else {"error", "partial", "background_tasks"}
        )
        if (
            set(result) != expected
            or type(result["id"]) is not int
            or result["id"] != ident
        ):
            raise ValueError("response shape or ID")
        if result["status"] not in (
            {"ready"}
            if initial
            else {"returned", "exception", "background_tasks", "output_limit"}
        ):
            raise ValueError("response status")
        for key in ("stdout", "stderr"):  # Validate both text streams.
            if not isinstance(result[key], str) or len(result[key].encode()) > MAX_TEXT:
                raise ValueError("text output limit")
        images = result["images"]  # Worker-supplied screenshots.
        if (
            not isinstance(images, list)
            or len(images) > 2
            or not all(isinstance(image, str) for image in images)
        ):
            raise ValueError("image output limit")
        # Startup metadata and execution metadata have different required shapes.
        if initial:
            if (
                len(images) != 1
                or not isinstance(result["browser"], dict)
                or set(result["browser"]) != {"engine", "version"}
                or result["browser"]["engine"] != "chromium"
                or not isinstance(result["browser"]["version"], str)
                or not isinstance(result["playwright"], str)
            ):
                raise ValueError("browser metadata")
        elif (
            type(result["partial"]) is not bool
            or type(result["background_tasks"]) is not bool
            or result["error"] is not None
            and (
                not isinstance(result["error"], str)
                or len(result["error"].encode()) > MAX_TEXT
            )
        ):
            raise ValueError("execution metadata")
        return result
    except (ValueError, TypeError, KeyError, ProtocolError) as error:
        raise WorkerProtocolError("malformed worker response") from error


class CodeContainer:
    """Owned app and worker inside a mountless Docker Sandbox.

    Inner network-none containers preserve the worker/capture boundary. Trusted
    subclasses must use the sandbox transport, never the host Docker daemon.
    """

    target = "synthetic-form"  # Default fixture target.

    # Pin image and initialize resource ownership.
    def __init__(self, image: str) -> None:
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", image):
            raise ValueError("Supply an immutable local image ID, not a mutable tag")
        self.image = image  # Immutable image ID.
        self.prefix = f"c4b-{uuid.uuid4().hex}"  # Unique attempt identity.
        self.app = f"{self.prefix}-app"  # Fixture container name.
        self.worker = f"{self.prefix}-worker"  # Worker container name.
        self.capture = f"{self.prefix}-capture"  # Capture container name.
        self.url: str | None = None  # Fixture loopback URL.
        self.audit: Message = {}  # Isolation audit evidence.
        # Attached worker process.
        self.process: asyncio.subprocess.Process | None = None
        self.stderr: asyncio.Task[bytes] | None = None  # Stderr guard task.
        # Stderr overflow failure.
        self.raw_output_error: WorkerOutputError | None = None
        self.next_id = 0  # Next request identifier.
        self.worker_stopped = False  # Worker cleanup status.
        self.owned: list[str] = []  # Attempted container names.
        self.created_ids: dict[str, str] = {}  # Verified creation IDs.
        self._busy = False  # Exchange in progress.
        from harness.sandbox import Sandbox

        self.sandbox = Sandbox(self.prefix, image)  # Owned sandbox transport.

    # Run Docker through the sandbox.
    async def docker_command(
        self, *args: str, timeout: float = 10, cap: int = MAX_REPLY
    ) -> bytes:
        return await self.sandbox.command(*args, timeout=timeout, cap=cap)

    # Spawn Docker through the sandbox.
    async def spawn_docker(
        self, *args: str, **kwargs: Any
    ) -> asyncio.subprocess.Process:
        return await self.sandbox.spawn(*args, **kwargs)

    # Build resource and isolation flags.
    def flags(self, name: str, user: int, network: str) -> list[str]:
        return [
            "--name",
            name,
            "--label",
            f"harness.attempt={self.prefix}",
            "--network",
            network,
            "--user",
            f"{user}:{user}",
            "--cgroupns",
            "private",
            "--ipc",
            "private",
            "--read-only",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "--cpus",
            "1",
            "--memory",
            str(MEMORY),
            "--memory-swap",
            str(MEMORY),
            "--pids-limit",
            "256",
            "--shm-size",
            "64m",
            "--tmpfs",
            "/tmp:rw,noexec,nosuid,size=128m",
            "--tmpfs",
            f"/work:rw,noexec,nosuid,size=128m,uid={user},gid={user},mode=700",
            "--env",
            "HOME=/work",
            "--env",
            "GPG_KEY=",
            "--env",
            "PYTHONUNBUFFERED=1",
            "--env",
            "PYTHONDONTWRITEBYTECODE=1",
            "--workdir",
            "/work",
            "--entrypoint",
            "python",
            "--log-driver",
            "none",
        ]

    # Verify Docker applied required isolation.
    async def inspect(self, name: str, user: int, network: str) -> Message:
        # Container inspection.
        data = json.loads(await self.docker_command("inspect", name))[0]
        host, config = data["HostConfig"], data["Config"]  # Configuration sections.
        mounts = data.get("Mounts", [])  # Container mounts.
        # Environment names.
        env_names = [item.split("=", 1)[0] for item in config.get("Env", [])]
        rejected = sorted(set(env_names) - ALLOWED_ENVIRONMENT)  # Unapproved names.
        if rejected:
            # Record rejected names.
            self.audit["rejected_environment_names"] = rejected
            raise IsolationError("Unapproved container environment; execution disabled")
        # Fail closed on unexpected mounts, privileges, resources, or networking.
        if (
            data["Image"] != self.image
            or config["User"] != f"{user}:{user}"
            or host["NetworkMode"] != network
            or not host["ReadonlyRootfs"]
            or host["Privileged"]
            or host.get("Binds")
            or any(mount["Type"] != "tmpfs" for mount in mounts)
            or host.get("PidMode") not in {"", "private"}
            or host.get("IpcMode") != "private"
            or host.get("CgroupnsMode") != "private"
            or host.get("Devices")
            or "ALL" not in host.get("CapDrop", [])
            or host.get("CapAdd")
            or not any(
                item.startswith("no-new-privileges")
                for item in host.get("SecurityOpt", [])
            )
            or host["Memory"] != MEMORY
            or host["MemorySwap"] != MEMORY
            or host["NanoCpus"] != 1_000_000_000
            or host["PidsLimit"] != 256
            or host.get("PortBindings")
            or host.get("LogConfig", {}).get("Type") != "none"
            or any(
                item.startswith("GPG_KEY=") and item != "GPG_KEY="
                for item in config.get("Env", [])
            )
        ):
            raise IsolationError("Container isolation audit failed; execution disabled")
        return {
            "image": data["Image"],
            "user": config["User"],
            "network_mode": network,
            "read_only_root": True,
            "host_mounts": False,
            "cap_drop": host["CapDrop"],
            "no_new_privileges": True,
            "memory_bytes": host["Memory"],
            "pids": host["PidsLimit"],
            "nano_cpus": host["NanoCpus"],
            "tmpfs": host.get("Tmpfs"),
            "environment_names": env_names,
        }

    # Record ownership before container creation.
    async def create(
        self,
        name: str,
        user: int,
        network: str,
        *command: str,
        interactive: bool = False,
    ) -> None:
        self.owned.append(name)  # Also clean up a create whose outcome becomes unknown.
        result = await self.docker_command(  # Docker creation response.
            "create",
            *(["-i"] if interactive else []),
            *self.flags(name, user, network),
            self.image,
            *command,
        )
        ident = result.decode("ascii").strip()  # Created container ID.
        if not re.fullmatch(r"[0-9a-f]{64}", ident):
            raise IsolationError("Invalid Docker create ID")
        self.created_ids[name] = ident  # Record ownership identity.
        audit = await self.inspect(name, user, network)  # Verify isolation policy.
        self.audit[name.rsplit("-", 1)[-1]] = audit  # Store container evidence.

    # Verify ownership before destructive operations.
    async def owned_id(self, name: str) -> str:
        """Resolve an owned name to its verified immutable ID before removal or kill."""
        if name not in self.owned:
            raise IsolationError("Container creation was not attempted")
        try:
            # Inspection response.
            data = json.loads(await self.docker_command("inspect", name, timeout=3))
            if not isinstance(data, list) or len(data) != 1:
                raise ValueError("inspect shape")
            item = data[0]  # Single inspected container.
            ident = item["Id"]  # Candidate immutable ID.
            if (
                not isinstance(ident, str)
                or not re.fullmatch(r"[0-9a-f]{64}", ident)
                or item["Name"] != f"/{name}"
                or (item["Config"].get("Labels") or {}).get("harness.attempt")
                != self.prefix
                or item["Image"] != self.image
                or (name in self.created_ids and self.created_ids[name] != ident)
            ):
                raise ValueError("container identity")
            return ident
        except (ValueError, TypeError, KeyError, IndexError, AttributeError) as error:
            raise IsolationError("Container identity verification failed") from error

    # Remove a verified owned container.
    async def remove_owned(self, name: str, *, timeout: float) -> None:
        ident = await self.owned_id(name)  # Verified container identity.
        await self.docker_command("rm", "--force", ident, timeout=timeout)
        self.owned.remove(name)
        self.created_ids.pop(name, None)

    # Start containers and verify kernel isolation.
    async def start(self) -> Message:
        await self.sandbox.start()
        self.audit["sandbox"] = self.sandbox.audit  # Store sandbox evidence.
        server = strict_object(  # Docker server metadata.
            (
                await self.docker_command(
                    "version", "--format", "{{json .Server}}", cap=65536
                )
            ).decode()
        )
        if server.get("Os") != "linux":
            raise IsolationError(
                "A Linux Docker engine is required; execution disabled"
            )
        self.audit["runtime"] = {  # Selected runtime metadata.
            key: server.get(key) for key in ("Version", "Os", "Arch", "KernelVersion")
        }
        # Only a loopback HTTP endpoint in the owned namespace is an allowed target.
        url = await self.start_app()  # Fixture endpoint.
        parsed = urlsplit(url)  # Parsed endpoint components.
        if (
            parsed.scheme != "http"
            or parsed.hostname != "127.0.0.1"
            or parsed.username is not None
            or parsed.password is not None
            or parsed.port is None
            or parsed.port == 0
            or parsed.path != "/"
            or parsed.query
            or parsed.fragment
        ):
            raise IsolationError("Invalid owned fixture target")
        self.url = url  # Record validated endpoint.
        # Share fixture networking, never host networking.
        # Fixture container ID.
        app_id = json.loads(await self.docker_command("inspect", self.app))[0]["Id"]
        await self.create(
            self.worker, 1000, f"container:{app_id}", "/opt/worker.py", interactive=True
        )
        self.process = await self.spawn_docker(  # Attached worker process.
            "start",
            "--attach",
            "--interactive",
            self.worker,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            limit=MAX_REPLY,
        )
        assert self.process.stderr is not None
        # Guard raw stderr.
        self.stderr = asyncio.create_task(self.guard_stderr(self.process.stderr))
        ready_result = await self.exchange(  # Worker startup response.
            {"op": "init", "url": self.url}, initial=True
        )
        # Trusted preflight runs before any generated code; default seccomp is required.
        kernel = strict_object(  # Observed kernel isolation.
            (
                await self.docker_command(
                    "exec",
                    self.worker,
                    "python",
                    "-c",
                    KERNEL_PROBE,
                    timeout=3,
                    cap=4096,
                )
            ).decode()
        )
        self.audit["kernel"] = kernel  # Store kernel evidence.
        if kernel != {
            "uid": 1000,
            "seccomp": "2",
            "no_new_privileges": "1",
            "effective_caps": "0000000000000000",
            "up_interfaces": ["lo"],
            "route_lines": 1,
            "vsock_blocked": True,
            "cgroup": {
                "memory.max": str(MEMORY),
                "memory.swap.max": "0",
                "pids.max": "256",
                "cpu.max": "100000 100000",
            },
        }:
            raise IsolationError(
                "Kernel isolation preflight failed; code execution disabled"
            )
        return ready_result

    # Start the isolated fixture.
    async def start_app(self) -> str:
        """Start the owned network-none app and return its loopback URL."""
        await self.create(self.app, 1001, "none", "/opt/fixture.py")
        await self.docker_command("start", self.app)
        # Trusted setup reads only its own fixture metadata, never a dev world.
        async with asyncio.timeout(15):
            while True:
                try:
                    ready = json.loads(  # Fixture readiness metadata.
                        await self.docker_command(
                            "exec",
                            self.app,
                            "cat",
                            "/work/ready.json",
                            timeout=2,
                            cap=4096,
                        )
                    )
                    url = ready["url"]  # Advertised fixture endpoint.
                    if not isinstance(url, str):
                        raise IsolationError("Invalid owned fixture target")
                    return url
                except IsolationError:
                    await asyncio.sleep(0.1)

    # Kill workers exceeding raw stderr limits.
    async def guard_stderr(self, stream: asyncio.StreamReader) -> bytes:
        try:
            return await read_capped(stream, MAX_TEXT)
        except WorkerProtocolError as error:
            # Persist overflow.
            self.raw_output_error = WorkerOutputError("raw stderr limit exceeded")
            try:
                ident = await self.owned_id(self.worker)  # Verify worker ownership.
                await self.docker_command("kill", ident, timeout=3)
            except IsolationError:
                pass  # Concurrent finalization may already have removed this worker.
            raise self.raw_output_error from error

    # Exchange bounded messages with matching IDs.
    async def exchange(self, command: Message, *, initial: bool = False) -> Message:
        if self.raw_output_error is not None:
            raise self.raw_output_error
        if self._busy or self.worker_stopped:
            raise WorkerError("Worker unavailable or execution already active")
        self._busy = True  # Block concurrent exchanges.
        try:
            ident = self.next_id  # Correlate request and response.
            self.next_id += 1  # Reserve next identifier.
            assert (
                self.process is not None
                and self.process.stdin is not None
                and self.process.stdout is not None
            )
            request = (  # Encoded newline-delimited request.
                json.dumps({"id": ident, **command}, ensure_ascii=False).encode()
                + b"\n"
            )
            if len(request) > 512 * 1024:
                raise WorkerProtocolError("input limit")
            self.process.stdin.write(request)
            await self.process.stdin.drain()
            # Pending worker reply.
            read = asyncio.create_task(self.process.stdout.readline())
            try:
                # Observe stderr failure alongside the reply instead of waiting blindly.
                waits: set[asyncio.Future[Any]] = {read}  # Concurrent failure signals.
                if self.stderr is not None:
                    waits.add(self.stderr)
                await asyncio.wait(waits, return_when=asyncio.FIRST_COMPLETED)
                if self.stderr is not None and self.stderr.done():
                    self.stderr.result()
                raw = await read  # Worker response line.
                if self.raw_output_error is not None:
                    raise self.raw_output_error
                if not raw or len(raw) > MAX_REPLY:
                    raise WorkerProtocolError("worker died or reply limit exceeded")
                return validate_response(raw, ident, initial=initial)
            except (ValueError, UnicodeError) as error:
                raise WorkerProtocolError(
                    "invalid or oversized worker stream"
                ) from error
            finally:
                if not read.done():
                    read.cancel()
                await asyncio.gather(read, return_exceptions=True)
        finally:
            self._busy = False  # Permit another exchange.

    # Execute code only inside isolated workers.
    async def execute(self, code: str) -> Message:
        return await self.exchange({"op": "execute", "code": code})

    # Remove worker and reap attached processes.
    async def stop_worker(self) -> None:
        if self.worker_stopped:
            return
        if self.worker in self.owned:
            await self.remove_owned(self.worker, timeout=5)
        if self.process is not None:
            try:
                async with asyncio.timeout(1):
                    await self.process.wait()
            except TimeoutError:
                try:
                    self.process.kill()
                except ProcessLookupError:
                    pass
                async with asyncio.timeout(1):
                    await self.process.wait()
        if self.stderr is not None:
            try:
                async with asyncio.timeout(0.5):
                    await asyncio.shield(self.stderr)
            except (WorkerOutputError, TimeoutError):
                pass
            if not self.stderr.done():
                self.stderr.cancel()
            await asyncio.gather(self.stderr, return_exceptions=True)
        self.worker_stopped = True  # Worker cleanup completed.

    # Read fixture-owned checkpoint state.
    async def checkpoint(self) -> Message:
        """Read app-owned state; trusted subclasses may supply an external checkpoint."""
        return strict_object(
            (
                await self.docker_command(
                    "exec",
                    self.app,
                    "cat",
                    "/work/state.json",
                    timeout=3,
                    cap=2 * 1024 * 1024,
                )
            ).decode()
        )

    # Capture independently after worker removal.
    async def final_state(self) -> tuple[Message, bytes, Message]:
        """Trusted snapshot AFTER the untrusted worker is gone, not its own claim."""
        if not self.worker_stopped or self.url is None:
            raise IsolationError(
                "Cannot independently capture while worker may still run"
            )
        state = await self.checkpoint()  # Independent fixture state.
        # Fixture container ID.
        app_id = json.loads(await self.docker_command("inspect", self.app))[0]["Id"]
        await self.create(
            self.capture,
            1002,
            f"container:{app_id}",
            "/opt/worker.py",
            "capture",
            self.url,
        )
        captured = strict_object(  # Trusted capture response.
            (
                await self.docker_command("start", "--attach", self.capture, timeout=10)
            ).decode()
        )
        if (
            set(captured) != {"images", "browser", "playwright"}
            or not isinstance(captured["images"], list)
            or len(captured["images"]) != 1
        ):
            raise IsolationError("Malformed trusted capture")
        return (
            state,
            png_bytes(captured["images"][0]),
            {"browser": captured["browser"], "playwright": captured["playwright"]},
        )

    # Clean resources without hiding primary failures.
    async def close(self) -> list[Message]:
        errors: list[Message] = []  # Cleanup failure records.
        try:
            await self.stop_worker()
        except Exception as error:  # noqa: BLE001 - cleanup must preserve the primary result
            errors.append(
                {
                    "resource": self.worker,
                    "id": self.created_ids.get(self.worker),
                    "type": type(error).__name__,
                }
            )
        for name in reversed(self.owned.copy()):  # Remove remaining owned containers.
            if name == self.worker:
                continue
            try:
                await self.remove_owned(name, timeout=10)
            except Exception as error:  # noqa: BLE001
                errors.append(
                    {
                        "resource": name,
                        "id": self.created_ids.get(name),
                        "type": type(error).__name__,
                    }
                )
        errors.extend(await self.sandbox.close())
        return errors
