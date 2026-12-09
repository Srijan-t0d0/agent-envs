"""Host-only ownership for a desktop sharing Harbor's firewall namespace."""

import asyncio
import hashlib
import json
import re
import secrets
import struct
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx

from harness.desktop import (
    DesktopCommandError,
    Executor,
    MissingDesktopFile,
    command,
    grade_archive,
)
from harness.evidence import save

# Runs before desktop startup. Harbor's own deny-all remains installed as well.
# Priority precedes Harbor's TCP redirection; no DNS/ICMP/local-destination bypass.
FIREWALL = """table inet desktop_guard {
 chain output {
  type filter hook output priority -150; policy drop;
  ct direction reply tcp sport { 5900, 6080 } counter accept
  oifname "lo" ip daddr 127.0.0.1 tcp dport 5900 counter accept
  counter drop
 }
 chain input {
  type filter hook input priority -150; policy drop;
  tcp dport 6080 ct direction original counter accept
  iifname "lo" ip saddr 127.0.0.1 tcp dport 5900 counter accept
  iifname "lo" ip saddr 127.0.0.1 tcp sport 5900 ct direction reply counter accept
  counter drop
 }
 chain forward {
  type filter hook forward priority -150; policy drop;
 }
}
"""
LABEL = "harness.desktop"
# Pin reviewed content/config, not just an operator-supplied immutable identifier.
FIREWALL_FINGERPRINT = (
    "5611baba8ef4a5ffa3982625b430b1be31f7a3f880d479497d912ea7d81cf5d6"
)
READER_IMAGE = "sha256:b18b261e1b4974b4f321451ad5251ded85abb22c2b8b262da527dda1d031ab30"
# The desktop is frozen. The reader cannot write through either descriptor.
READ_FILE = r"""import io,os,stat,sys,tarfile
root=os.open('/proc/1/root/workspace',os.O_RDONLY|os.O_DIRECTORY)
with tarfile.open(fileobj=sys.stdout.buffer,mode='w|') as archive:
 try: fd=os.open('note.txt',os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=root)
 except FileNotFoundError: fd=None
 except OSError: raise ValueError('unsafe source file')
 if fd is not None:
  with os.fdopen(fd,'rb') as file:
   info=os.fstat(file.fileno())
   if not stat.S_ISREG(info.st_mode) or info.st_size>16384: raise ValueError('unsafe type or size')
   data=file.read(16385)
   if len(data)>16384 or len(data)!=info.st_size: raise ValueError('unstable or oversized file')
   item=tarfile.TarInfo('note.txt'); item.size=len(data)
   archive.addfile(item,io.BytesIO(data))
os.close(root)
"""


EDITOR_LAYOUT = {"x": 42, "y": 80, "width": 1000, "height": 600}


class ReadinessMismatch(ValueError):
    pass


def check_readiness(ready: Any) -> None:
    """Scripted coordinates assume this exact display, window manager and editor."""
    try:
        editor = ready["editor"]
        problems = [
            name
            for name, ok in (
                ("display", ready["display"] == "1280 720"),
                ("depth", ready["depth"] == 24),
                ("wm", ready["wm"].endswith('= "Openbox"')),
                ("editor_title", editor["title"].startswith("Untitled")),
                *(
                    (f"editor_{key}", editor[key] == value)
                    for key, value in EDITOR_LAYOUT.items()
                ),
            )
            if not ok
        ]
    except (KeyError, TypeError, AttributeError) as error:
        raise ReadinessMismatch(f"malformed readiness: {error!r}") from None
    if problems:
        raise ReadinessMismatch("readiness mismatch: " + ",".join(problems))


async def observer_auth(observer_url: str, password: str | None) -> bool:
    """Exercise RFB auth through published noVNC websocket, not private VNC."""
    from cryptography.hazmat.decrepit.ciphers.algorithms import TripleDES
    from cryptography.hazmat.primitives.ciphers import Cipher, modes
    from websockets.asyncio.client import connect
    from websockets.typing import Subprotocol

    url = urlsplit(observer_url)
    async with asyncio.timeout(8):
        async with connect(
            f"ws://{url.netloc}/websockify",
            subprotocols=[Subprotocol("binary")],
            max_size=1024 * 1024,
            proxy=None,
        ) as websocket:
            buffer = bytearray()

            async def read(size: int) -> bytes:
                while len(buffer) < size:
                    part = await websocket.recv()
                    if not isinstance(part, bytes):
                        raise TypeError("binary RFB required")
                    buffer.extend(part)
                result = bytes(buffer[:size])
                del buffer[:size]
                return result

            if await read(12) != b"RFB 003.008\n":
                raise ValueError("Unexpected RFB protocol")
            await websocket.send(b"RFB 003.008\n")
            count = (await read(1))[0]
            security_modes = await read(count)
            if security_modes != b"\x02":
                raise ValueError(
                    "VNC password authentication must be the only security type"
                )
            if password is None:
                return False  # Server requires auth before framebuffer access.
            await websocket.send(b"\x02")
            challenge = await read(16)
            key = bytes(
                int(f"{byte:08b}"[::-1], 2)
                for byte in password.encode().ljust(8, b"\0")
            )
            # DES is required by legacy VNC auth. Equal 3DES keys implement DES,
            # in-process so neither the password nor its reversible key enters argv.
            encryptor = Cipher(TripleDES(key * 3), modes.ECB()).encryptor()
            response = encryptor.update(challenge) + encryptor.finalize()
            await websocket.send(response)
            if await read(4) != b"\0\0\0\0":
                return False
            await websocket.send(b"\x01")  # Shared view; no exclusive takeover.
            header = await read(24)
            if struct.unpack(">HH", header[:4]) != (1280, 720):
                raise ValueError("Observer display geometry mismatch")
            name_size = struct.unpack(">I", header[20:24])[0]
            if name_size > 256:
                raise ValueError("Observer name too large")
            await read(name_size)
            # Acceptance's exact saved bytes would gain an X prefix if VNC input worked.
            await websocket.send(struct.pack(">BBHI", 4, 1, 0, ord("X")))
            await websocket.send(struct.pack(">BBHI", 4, 0, 0, ord("X")))
            return True


def image_id(value: str) -> str:
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", value):
        raise ValueError("Use an immutable local image ID")
    return value


async def recover(
    path: Path, *, receipt: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Explicit receipt recovery; a live owner can clean up despite disk failure."""
    if receipt is None:
        receipt = json.loads((path / "attempt.json").read_text())
    ident = receipt["attempt_id"]
    if not re.fullmatch(r"[0-9a-f]{32}", ident):
        raise ValueError("Invalid ownership receipt")
    errors = []
    uncertain = []
    for role in ("reader", "desktop", "firewall", "network"):
        item = receipt["resources"].get(role)
        if item is None:
            continue
        try:
            kind = "network" if role == "network" else "container"
            ids = (
                (
                    await command(
                        kind,
                        "ls",
                        "-q",
                        *([] if kind == "network" else ["-a"]),
                        "--no-trunc",
                        "--filter",
                        f"label={LABEL}={ident}",
                    )
                )
                .decode()
                .split()
            )
            matches = []
            for resource in ids:
                detail = json.loads(await command(kind, "inspect", resource))[0]
                name = detail["Name"].lstrip("/")
                if name != item["name"]:
                    continue
                labels = (
                    detail.get("Labels")
                    if kind == "network"
                    else detail["Config"]["Labels"]
                )
                if labels.get(LABEL) != ident or (
                    item.get("id") and detail["Id"] != item["id"]
                ):
                    raise ValueError("Ownership mismatch")
                if kind == "container" and detail["Image"] != item["image"]:
                    raise ValueError("Image mismatch")
                matches.append(detail["Id"])
                item["id"] = detail["Id"]
            if item.get("creation_intent") and not item.get("id") and not matches:
                uncertain.append(role)
            for resource in matches:
                if kind == "container":
                    await command("rm", "--force", "--volumes", resource)
                else:
                    await command("network", "rm", resource)
        except Exception as error:  # noqa: BLE001 - attempt each independently owned resource
            errors.append({"role": role, "type": type(error).__name__})
    try:
        save(path / "attempt.json", receipt)
    except OSError as error:
        errors.append({"role": "evidence", "type": type(error).__name__})
    remaining = {}
    for kind in ("container", "network"):
        remaining[kind] = (
            (
                await command(
                    kind,
                    "ls",
                    "-q",
                    *([] if kind == "network" else ["-a"]),
                    "--filter",
                    f"label={LABEL}={ident}",
                )
            )
            .decode()
            .split()
        )
    result = {
        "errors": errors,
        "remaining": remaining,
        "creation_outcome_unknown": uncertain,
        "removal_verified": not errors
        and not uncertain
        and not any(remaining.values()),
    }
    save(path / "cleanup.json", result)
    return result


class Desktop:
    def __init__(self, root: Path, image: str, firewall_image: str) -> None:
        self.image, self.firewall_image = image_id(image), image_id(firewall_image)
        self.ident = uuid.uuid4().hex
        self.path = root / self.ident
        self.receipt: dict[str, Any] = {
            "attempt_id": self.ident,
            "agent_mode": "desktop",
            "coordinate_space": "desktop_pixels",
            "provider": None,
            "human_intervention": False,
            "observer_input": "disabled_at_vnc_server",
            "resources": {
                role: {
                    "name": f"desktop-{self.ident}-{role}",
                    "id": None,
                    **(
                        {
                            "image": image
                            if role == "desktop"
                            else READER_IMAGE
                            if role == "reader"
                            else firewall_image
                        }
                        if role != "network"
                        else {}
                    ),
                }
                for role in ("desktop", "firewall", "network", "reader")
            },
            "writers_stopped": False,
            "final_state_captured": False,
            "grading_possible": False,
            "grade": None,
            "cleanup": None,
        }
        self.executor = Executor(self.name("desktop"), self.ident, self.path)
        self.password = secrets.token_urlsafe(
            6
        )  # Legacy VNC auth uses at most eight bytes.

    def name(self, role: str) -> str:
        name: str = self.receipt["resources"][role]["name"]
        return name

    def persist(self) -> None:
        save(self.path / "attempt.json", self.receipt)

    async def create(self, role: str, *args: str) -> bytes:
        item = self.receipt["resources"][role]
        item["creation_intent"] = True
        self.persist()
        result = await command(*args)
        item["id"] = result.decode().strip()
        self.persist()
        return result

    async def start(self, *, timeout: float = 60, fault: bool = False) -> Executor:
        if not 0 < timeout <= 180:
            raise ValueError("Invalid setup deadline")
        self.path.mkdir(parents=True, mode=0o700, exist_ok=False)
        self.persist()  # Ownership intent is durable before provisioning.
        secret_path = self.path / ".observer-password"
        secret_path.write_text(self.password)
        secret_path.chmod(0o600)
        try:
            async with asyncio.timeout(timeout):
                for image in (self.image, self.firewall_image):
                    info = json.loads(await command("image", "inspect", image))[0]
                    if info["Architecture"] != "arm64":
                        raise ValueError(
                            "This fixture explicitly requires native ARM64 images"
                        )
                    if image == self.firewall_image:
                        content = {
                            key: info[key]
                            for key in ("Architecture", "Os", "Config", "RootFS")
                        }
                        fingerprint = hashlib.sha256(
                            json.dumps(
                                content, sort_keys=True, separators=(",", ":")
                            ).encode()
                        ).hexdigest()
                        if fingerprint != FIREWALL_FINGERPRINT:
                            raise ValueError(
                                "Firewall image is not the reviewed Harbor derivative"
                            )
                self.receipt["resources"]["network"]["id"] = (
                    (
                        await self.create(
                            "network",
                            "network",
                            "create",
                            "--label",
                            f"{LABEL}={self.ident}",
                            self.name("network"),
                        )
                    )
                    .decode()
                    .strip()
                )
                self.persist()
                common = [
                    "--pull",
                    "never",
                    "--label",
                    f"{LABEL}={self.ident}",
                    "--read-only",
                    "--cap-drop",
                    "ALL",
                    "--security-opt",
                    "no-new-privileges:true",
                    "--memory-swap",
                    "256m",
                    "--memory",
                    "256m",
                    "--cpus",
                    "0.5",
                    "--pids-limit",
                    "128",
                    "--log-driver",
                    "local",
                    "--log-opt",
                    "max-size=1m",
                    "--log-opt",
                    "max-file=2",
                ]
                fw = (
                    (
                        await self.create(
                            "firewall",
                            "create",
                            "--name",
                            self.name("firewall"),
                            *common,
                            "--network",
                            self.name("network"),
                            "--cap-add",
                            "NET_ADMIN",
                            "--cap-add",
                            "NET_RAW",
                            "--tmpfs",
                            "/tmp:rw,nosuid,nodev,noexec,size=16m,mode=1777",
                            "--publish",
                            "127.0.0.1::6080",
                            "--env",
                            "EGRESS_CONTROL_INITIAL_NETWORK_MODE=no-network",
                            "--entrypoint",
                            "/opt/egress-sidecar/entrypoint.sh",
                            self.firewall_image,
                        )
                    )
                    .decode()
                    .strip()
                )
                self.receipt["resources"]["firewall"]["id"] = fw
                self.persist()
                await command("start", fw)
                while True:
                    try:
                        await command(
                            "exec",
                            fw,
                            "test",
                            "-f",
                            "/tmp/harbor-docker-egress-control-sidecar.ready",
                            timeout=2,
                        )
                        break
                    except RuntimeError:
                        await asyncio.sleep(0.1)
                await command(
                    "exec", "-i", fw, "nft", "-f", "-", data=FIREWALL.encode()
                )
                rules = (await command("exec", fw, "nft", "list", "ruleset")).decode()
                (self.path / "firewall.nft").write_text(rules)
                if fault:
                    raise RuntimeError("Injected startup failure")
                desktop = (
                    (
                        await self.create(
                            "desktop",
                            "create",
                            "--name",
                            self.name("desktop"),
                            *common,
                            "--network",
                            f"container:{fw}",
                            "--user",
                            "1000:1000",
                            "--tmpfs",
                            "/tmp:rw,nosuid,nodev,noexec,size=64m,mode=1777",
                            "--tmpfs",
                            "/home/desktop:rw,nosuid,nodev,noexec,size=32m,uid=1000,gid=1000,mode=700",
                            "--tmpfs",
                            "/workspace:rw,nosuid,nodev,noexec,size=16m,uid=1000,gid=1000,mode=700",
                            self.image,
                        )
                    )
                    .decode()
                    .strip()
                )
                self.receipt["resources"]["desktop"]["id"] = desktop
                self.persist()
                await command("start", desktop)
                await command(
                    "exec",
                    "-i",
                    desktop,
                    "/usr/bin/python3",
                    "/opt/desktop/guest.py",
                    "password",
                    data=self.password.encode(),
                    timeout=10,
                )
                while True:
                    try:
                        ready = json.loads(
                            await self.executor.guest(
                                "/usr/bin/python3", "/opt/desktop/guest.py", "readiness"
                            )
                        )
                        self.receipt["ready"] = ready
                        check_readiness(ready)
                        await self.executor.capture(role="setup")
                        break
                    except (RuntimeError, ValueError, TimeoutError) as error:
                        if isinstance(error, TimeoutError):
                            self.receipt["readiness_timeouts"] = (
                                self.receipt.get("readiness_timeouts", 0) + 1
                            )
                        elif isinstance(error, ReadinessMismatch):
                            # Layout may still be settling; keep the latest reason.
                            self.receipt["readiness_rejected"] = str(error)
                        await asyncio.sleep(0.15)
                self.receipt.pop("readiness_rejected", None)
                self.receipt["setup_checks"] = {"layout": True}
                fw_info = json.loads(await command("inspect", fw))[0]
                port = int(
                    fw_info["NetworkSettings"]["Ports"]["6080/tcp"][0]["HostPort"]
                )
                self.receipt["observer_url"] = f"http://127.0.0.1:{port}/vnc.html"
                async with httpx.AsyncClient(trust_env=False, timeout=1) as client:
                    while True:
                        try:
                            response = await client.get(self.receipt["observer_url"])
                            if response.status_code == 200:
                                break
                        except httpx.HTTPError:
                            pass
                        await asyncio.sleep(0.1)
                # Static noVNC pages are not framebuffer readiness: require RFB
                # password auth, refusal without it, and the fixed geometry.
                if await observer_auth(self.receipt["observer_url"], None):
                    raise RuntimeError("Observer framebuffer reachable without auth")
                if await observer_auth(self.receipt["observer_url"], "wrong123"):
                    raise RuntimeError("Observer accepted a wrong password")
                if not await observer_auth(self.receipt["observer_url"], self.password):
                    raise RuntimeError("Observer rejected the attempt password")
                self.receipt["setup_checks"]["observer_rfb_auth"] = True
                runtime = json.loads(await command("inspect", desktop, fw))
                save(self.path / "runtime.json", {"containers": runtime})
                self.receipt["state"] = "ready"
                # Egress/privilege probes run separately (desktop_check.isolation).
                self.receipt["isolation_verified"] = False
                self.persist()
                return self.executor
        except BaseException as primary:
            self.receipt["primary_error"] = {
                "phase": "setup",
                "type": type(primary).__name__,
            }
            try:
                await self.close()
            except Exception as error:  # noqa: BLE001 - preserve setup/cancellation error
                self.receipt["cleanup_error"] = type(error).__name__
            raise

    def mark_isolation_verified(self, check: dict[str, Any]) -> None:
        save(self.path / "isolation.json", check)
        self.receipt["isolation_verified"] = True
        self.persist()

    def verified_executor(self) -> Executor:
        """The only executor handle a model-driven attempt may receive."""
        checks = self.receipt.get("setup_checks", {})
        if not (
            self.receipt.get("state") == "ready"
            and checks.get("layout")
            and checks.get("observer_rfb_auth")
            and self.receipt.get("isolation_verified")
        ):
            raise RuntimeError("Desktop is not ready and isolation-verified")
        return self.executor

    async def freeze_and_grade(self, expected: bytes) -> dict[str, Any] | None:
        self.executor.stopped = True
        async with asyncio.timeout(30):
            async with self.executor.lock:
                return await self._freeze_and_grade(expected)

    async def _freeze_and_grade(self, expected: bytes) -> dict[str, Any] | None:
        # Pause all guest processes, including possible hidden editor/terminal writers.
        # tmpfs remains mounted so the stopped writer's exact file can be copied.
        self.executor.stopped = True
        # The image is taken while the desktop still runs; a timed-out guest
        # utility may change the file after it. Graded bytes come only from the
        # frozen state, so the image is labelled pre-freeze, never final.
        self.receipt["final_image_synchronized_with_grade"] = False
        try:
            self.receipt["pre_freeze_observation_id"] = await self.executor.capture(
                role="pre_freeze"
            )
        except Exception as error:  # noqa: BLE001
            self.receipt["pre_freeze_evidence_error"] = type(error).__name__
        await command("pause", self.name("desktop"))
        info = json.loads(await command("inspect", self.name("desktop")))[0]
        self.receipt["writers_stopped"] = info["State"]["Paused"] is True
        if not self.receipt["writers_stopped"]:
            raise RuntimeError("Cannot grade while writers may run")
        try:
            self.executor.record(
                {
                    "event": "freeze",
                    "desktop_state": "paused",
                    "after_observation_id": self.receipt.get(
                        "pre_freeze_observation_id"
                    ),
                    "graded_state": "frozen_after_this_event",
                }
            )
        except OSError as error:
            self.executor.evidence_errors.append(type(error).__name__)
        self.persist()
        try:
            reader = (
                (
                    await self.create(
                        "reader",
                        "create",
                        "--name",
                        self.name("reader"),
                        "--pull",
                        "never",
                        "--label",
                        f"{LABEL}={self.ident}",
                        "--network",
                        "none",
                        "--pid",
                        f"container:{self.name('desktop')}",
                        "--user",
                        "1000:1000",
                        "--read-only",
                        "--cap-drop",
                        "ALL",
                        "--security-opt",
                        "no-new-privileges:true",
                        "--memory",
                        "64m",
                        "--memory-swap",
                        "64m",
                        "--cpus",
                        "0.5",
                        "--pids-limit",
                        "16",
                        "--log-driver",
                        "none",
                        READER_IMAGE,
                        "python",
                        "-c",
                        READ_FILE,
                    )
                )
                .decode()
                .strip()
            )
            self.receipt["resources"]["reader"]["id"] = reader
            self.persist()
            archive = await command("start", "--attach", reader, cap=65536)
            (self.path / "final-file.tar").write_bytes(archive)
            self.receipt["final_state_captured"] = True
            result = grade_archive(archive, expected)
            (self.path / "final-note.txt").write_bytes(
                result["content_utf8"].encode("utf-8")
            )
            self.receipt["final_state_captured"] = True
            self.receipt["grading_possible"] = True
            self.receipt["grade"] = result
        except DesktopCommandError as error:
            self.receipt["verification_error"] = type(error).__name__
        except ValueError as error:
            self.receipt["grade"] = {
                "pass": False,
                "source": "independent_host_bytes",
                "reason": "file_missing"
                if isinstance(error, MissingDesktopFile)
                else type(error).__name__,
            }
            self.receipt["grading_possible"] = True
        self.persist()
        save(self.path / "grade.json", {"grade": self.receipt["grade"]})
        grade: dict[str, Any] | None = self.receipt["grade"]
        return grade

    async def close(self) -> None:
        self.executor.stopped = True

        async def finalize() -> None:
            # Cleanup is independent of evidence storage success.
            if not self.receipt["writers_stopped"]:
                try:
                    await self.executor.release()
                except Exception as error:  # noqa: BLE001
                    self.receipt["release_error"] = type(error).__name__
            async with asyncio.timeout(45):
                result = await recover(self.path, receipt=self.receipt)
            self.receipt["cleanup"] = result
            self.receipt["evidence_errors"] = self.executor.evidence_errors
            self.receipt["state"] = (
                "removed" if result["removal_verified"] else "cleanup_failed"
            )
            self.persist()
            if not result["removal_verified"]:
                raise RuntimeError(
                    "Owned resource removal is unconfirmed; inspect cleanup receipt"
                )

        task = asyncio.create_task(finalize())
        cancelled = False
        while True:
            try:
                await asyncio.shield(task)
                break
            except asyncio.CancelledError:
                cancelled = True
        if cancelled:
            raise asyncio.CancelledError
