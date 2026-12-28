"""Per-attempt sbx ownership and isolation checks."""

import asyncio
import json
import os
import re
import tempfile
import uuid
from pathlib import Path
from typing import Any

from harness.code_container import MAX_REPLY, MAX_TEXT, IsolationError, read_capped
from harness.provider import Message

KIT = "docker.io/sbx/shell@sha256:13d250dc2795739484b6e99e1fab3d482b8d2dcf32268181b86e97bd44750ef5"


async def _kill(process: asyncio.subprocess.Process) -> None:
    if process.returncode is None:
        try:
            process.kill()
        except ProcessLookupError:
            pass
    await process.wait()


async def _cli(*args: str, timeout: float = 10, cap: int = MAX_REPLY) -> bytes:
    process = await asyncio.create_subprocess_exec(
        *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    assert process.stdout is not None and process.stderr is not None
    tasks = [
        asyncio.create_task(read_capped(process.stdout, cap)),
        asyncio.create_task(read_capped(process.stderr, MAX_TEXT)),
    ]
    try:
        async with asyncio.timeout(timeout):
            out, _ = await asyncio.gather(*tasks)
            if await process.wait() != 0:
                raise IsolationError("sandbox CLI failed; diagnostics withheld")
            return out
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await _kill(process)


def _json(data: bytes) -> Any:
    try:
        return json.loads(data)
    except (ValueError, UnicodeError) as error:
        raise IsolationError("invalid sandbox JSON") from error


async def _lookup(name: str) -> str | None:
    result = _json(await _cli("sbx", "ls", "--json"))
    if not isinstance(result, list) or any(not isinstance(row, dict) for row in result):
        raise IsolationError("invalid sandbox list")
    matches = [row for row in result if row.get("name") == name]
    if not matches:
        return None
    if len(matches) != 1:
        raise IsolationError("ambiguous sandbox name")
    ident = matches[0].get("id")
    try:
        if not isinstance(ident, str) or str(uuid.UUID(ident)) != ident:
            raise ValueError
    except ValueError as error:
        raise IsolationError("invalid sandbox identity") from error
    return ident


def _journal_write(path: Path, data: dict[str, Any]) -> None:
    # Refuse replacing a symlink even though os.replace itself would not follow it.
    if path.is_symlink():
        raise IsolationError("journal is a symlink")
    fd, temp = tempfile.mkstemp(prefix=".sandbox-", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as stream:
            json.dump(data, stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def _journal_read(path: Path) -> Any:
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        import stat

        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise IsolationError("journal is not a regular file")
        with os.fdopen(fd, "rb", closefd=False) as stream:
            data = stream.read(MAX_TEXT + 1)
        if len(data) > MAX_TEXT:
            raise IsolationError("journal too large")
        return _json(data)
    finally:
        os.close(fd)


async def _transfer(name: str, image: str, timeout: float = 180) -> None:
    read_fd, write_fd = os.pipe()
    processes: list[asyncio.subprocess.Process] = []
    tasks: list[asyncio.Task[bytes]] = []
    try:
        async with asyncio.timeout(timeout):
            producer = await asyncio.create_subprocess_exec(
                "docker",
                "image",
                "save",
                image,
                stdout=write_fd,
                stderr=asyncio.subprocess.PIPE,
            )
            processes.append(producer)
            os.close(write_fd)
            write_fd = -1
            consumer = await asyncio.create_subprocess_exec(
                "sbx",
                "exec",
                "-i",
                name,
                "docker",
                "image",
                "load",
                stdin=read_fd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            processes.append(consumer)
            os.close(read_fd)
            read_fd = -1
            assert producer.stderr and consumer.stdout and consumer.stderr
            tasks = [
                asyncio.create_task(read_capped(producer.stderr, MAX_TEXT)),
                asyncio.create_task(read_capped(consumer.stdout, MAX_TEXT)),
                asyncio.create_task(read_capped(consumer.stderr, MAX_TEXT)),
            ]
            await asyncio.gather(*tasks)
            if await producer.wait() != 0 or await consumer.wait() != 0:
                raise IsolationError("image transfer failed; diagnostics withheld")
    finally:
        if read_fd != -1:
            os.close(read_fd)
        if write_fd != -1:
            os.close(write_fd)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await asyncio.gather(*(_kill(process) for process in processes))


class Sandbox:
    def __init__(self, name: str, image: str, journal: Path | None = None) -> None:
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.-]+", name):
            raise ValueError("invalid sandbox name")
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", image):
            raise ValueError("immutable image ID required")
        self.name, self.image, self.journal = name, image, journal
        self.ident: str | None = None
        self.audit: Message = {}
        self._attempted = False

    def _record(self, state: str) -> None:
        if self.journal is not None:
            _journal_write(
                self.journal,
                {
                    "name": self.name,
                    "image": self.image,
                    "id": self.ident,
                    "kit": KIT,
                    "state": state,
                },
            )

    async def _verify(self) -> bool:
        current = await _lookup(self.name)
        if current is None:
            return False
        if self.ident is None or current != self.ident:
            raise IsolationError("sandbox identity unknown or changed")
        return True

    async def start(self) -> None:
        if self._attempted or await _lookup(self.name) is not None:
            raise IsolationError("sandbox name already used")
        if self.journal is not None and (
            self.journal.exists() or self.journal.is_symlink()
        ):
            raise IsolationError("sandbox journal already exists")
        self._record("intent")
        self._attempted = True
        await _cli(
            "sbx",
            "--no-input",
            "create",
            "--name",
            self.name,
            "--cpus",
            "2",
            "--memory",
            "2g",
            "--skills",
            "off",
            "--static-mcp",
            "none",
            "--deny-network",
            "**",
            "--no-progress",
            KIT,
            timeout=180,
        )
        self.ident = await _lookup(self.name)
        if self.ident is None:
            raise IsolationError("created sandbox not found")
        self._record("created")
        if not await self._verify():
            raise IsolationError("sandbox disappeared")
        config = _json(await _cli("sbx", "inspect", self.name, "--json"))
        if not isinstance(config, dict) or not (
            config.get("name") == self.name
            and config.get("agent") == "shell"
            and isinstance(config.get("kits"), list)
            and KIT in config["kits"]
            and config.get("state") == "running"
            and config.get("cpus") == 2
            and config.get("memory") == "2g"
            and config.get("runtime_mounts") == []
            and config.get("host_mounts") == []
            and config.get("network_policy", {}).get("scope") == "sandbox"
        ):
            raise IsolationError("sandbox configuration audit failed")
        if not await self._verify():
            raise IsolationError("sandbox disappeared")
        policy = _json(await _cli("sbx", "policy", "ls", self.name, "--json"))
        rules = policy.get("rules") if isinstance(policy, dict) else None
        if not isinstance(rules, list) or not any(
            isinstance(r, dict)
            and r.get("scope") == f"sandbox:{self.name}"
            and r.get("resource_type") == "network"
            and r.get("decision") == "deny"
            and r.get("resources") == ["**"]
            and r.get("status") == "active"
            for r in rules
        ):
            raise IsolationError("sandbox network policy audit failed")
        if not await self._verify():
            raise IsolationError("sandbox disappeared")
        await _transfer(self.name, self.image)
        actual = (
            (await self.command("image", "inspect", self.image, "--format", "{{.Id}}"))
            .decode()
            .strip()
        )
        if actual != self.image:
            raise IsolationError("transferred image identity mismatch")
        daemon = (await self.command("info", "--format", "{{.ID}}")).decode().strip()
        host_daemon = (
            (await _cli("docker", "info", "--format", "{{.ID}}")).decode().strip()
        )
        if not daemon or not host_daemon or daemon == host_daemon:
            raise IsolationError("sandbox must use a separate Docker daemon")
        self.audit = {
            "config": config,
            "policy": policy,
            "docker_daemon_id": daemon,
            "host_docker_daemon_id": host_daemon,
        }
        self._record("ready")

    async def command(
        self, *args: str, timeout: float = 10, cap: int = MAX_REPLY
    ) -> bytes:
        if not await self._verify():
            raise IsolationError("sandbox absent")
        return await _cli(
            "sbx", "exec", self.name, "docker", *args, timeout=timeout, cap=cap
        )

    async def spawn(self, *args: str, **kwargs: Any) -> asyncio.subprocess.Process:
        if not await self._verify():
            raise IsolationError("sandbox absent")
        return await asyncio.create_subprocess_exec(
            "sbx", "exec", "-i", self.name, "docker", *args, **kwargs
        )

    async def close(self) -> list[Message]:
        if not self._attempted:
            return []
        try:
            if self.ident is None:
                raise IsolationError("sandbox creation outcome unresolved")
            if await self._verify():
                await _cli("sbx", "rm", "--force", self.name, timeout=30)
                if await _lookup(self.name) is not None:
                    raise IsolationError("sandbox removal not confirmed")
            self._record("removed")
            self._attempted = False
            return []
        except Exception as error:  # noqa: BLE001 - cleanup reports faults without masking the primary result
            return [
                {
                    "resource": self.name,
                    "type": type(error).__name__,
                    "message": str(error),
                }
            ]


async def recover_sandbox(journal: Path, name: str, image: str) -> list[Message]:
    try:
        sandbox = Sandbox(name, image, journal)
        data = _journal_read(journal)
        if (
            not isinstance(data, dict)
            or set(data) != {"name", "image", "id", "kit", "state"}
            or (
                data["name"] != name
                or data["image"] != image
                or data["kit"] != KIT
                or data["state"] not in {"intent", "created", "ready", "removed"}
            )
        ):
            raise IsolationError("invalid sandbox journal")
        sandbox.ident = data["id"]
        if sandbox.ident is not None:
            if (
                not isinstance(sandbox.ident, str)
                or str(uuid.UUID(sandbox.ident)) != sandbox.ident
            ):
                raise IsolationError("invalid journal identity")
        elif data["state"] != "intent":
            raise IsolationError("missing journal identity")
        sandbox._attempted = data["state"] != "removed"
        return await sandbox.close()
    except (OSError, ValueError, IsolationError) as error:
        return [{"resource": name, "type": type(error).__name__, "message": str(error)}]
