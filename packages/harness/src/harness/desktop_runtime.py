"""Host-only ownership for a desktop sharing Harbor's firewall namespace."""

import asyncio
import hashlib
import json
import re
import secrets
import uuid
from pathlib import Path
from typing import Any

import httpx

from harness.desktop import LABEL, DesktopCommandError, Executor, command
from harness.desktop_files import (
    MAX_TREE,
    READ_FILE,
    READ_TREE,
    MissingDesktopFile,
    Tree,
    grade_archive,
    grade_tree,
    tree_archive,
)
from harness.desktop_firewall import (
    FIREWALL_FINGERPRINT,
    FORWARD_MARK,
    HOST_ALIAS,
    firewall_rules,
)
from harness.desktop_observer import observer_auth
from harness.desktop_profiles import OPENBOX, Profile, ReadinessMismatch
from harness.evidence import save

# Runs the reader scripts of desktop_files beside a frozen desktop.
READER_IMAGE = "sha256:b18b261e1b4974b4f321451ad5251ded85abb22c2b8b262da527dda1d031ab30"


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


def _limits(memory_mb: int, cpus: float, pids: int) -> list[str]:
    return [
        *("--memory-swap", f"{memory_mb}m"),
        *("--memory", f"{memory_mb}m"),
        *("--cpus", str(cpus)),
        *("--pids-limit", str(pids)),
    ]


class Desktop:
    def __init__(
        self,
        root: Path,
        image: str,
        firewall_image: str,
        *,
        profile: Profile = OPENBOX,
        files: Tree | None = None,
        app_port: int | None = None,
    ) -> None:
        """files seeds /workspace; app_port is the one host loopback port offered."""
        self.image, self.firewall_image = image_id(image), image_id(firewall_image)
        self.profile, self.files, self.app_port = profile, files, app_port
        if profile is OPENBOX and (files is not None or app_port is not None):
            raise ValueError("The Openbox profile has no files or app")
        self.ident = uuid.uuid4().hex
        self.path = root / self.ident
        self.receipt: dict[str, Any] = {
            "attempt_id": self.ident,
            "agent_mode": "desktop",
            "coordinate_space": "desktop_pixels",
            "profile": profile.name,
            "app_port": app_port,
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
                await self._check_images()
                fw = await self._start_firewall()
                if fault:
                    raise RuntimeError("Injected startup failure")
                desktop = await self._start_guest(fw)
                await self._wait_until_ready()
                await self._check_observer(fw)
                runtime = json.loads(await command("inspect", desktop, fw))
                save(self.path / "runtime.json", {"containers": runtime})
                self.receipt["state"] = "ready"
                # Egress/privilege probes run separately (desktop_isolation.isolation).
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

    async def _check_images(self) -> None:
        """Native images only, and exactly the reviewed firewall."""
        for image in (self.image, self.firewall_image):
            info = json.loads(await command("image", "inspect", image))[0]
            if info["Architecture"] != "arm64":
                raise ValueError("This fixture explicitly requires native ARM64 images")
            if image == self.firewall_image:
                content = {
                    key: info[key] for key in ("Architecture", "Os", "Config", "RootFS")
                }
                fingerprint = hashlib.sha256(
                    json.dumps(content, sort_keys=True, separators=(",", ":")).encode()
                ).hexdigest()
                if fingerprint != FIREWALL_FINGERPRINT:
                    raise ValueError(
                        "Firewall image is not the reviewed Harbor derivative"
                    )

    def _common_options(self) -> list[str]:
        """Confinement shared by the sidecar and the desktop."""
        return [
            "--pull",
            "never",
            "--label",
            f"{LABEL}={self.ident}",
            "--read-only",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges:true",
            "--log-driver",
            "local",
            "--log-opt",
            "max-size=1m",
            "--log-opt",
            "max-file=2",
        ]

    async def _start_firewall(self) -> str:
        """Start the sidecar that owns the network; everything is denied from here on."""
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
        fw = (
            (
                await self.create(
                    "firewall",
                    "create",
                    "--name",
                    self.name("firewall"),
                    *self._common_options(),
                    *_limits(256, 0.5, 128),
                    *(
                        ["--add-host", f"{HOST_ALIAS}:host-gateway"]
                        if self.app_port is not None
                        else []
                    ),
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
        app = (
            (await self._host_address(fw), self.app_port)
            if self.app_port is not None
            else None
        )
        await command(
            "exec",
            "-i",
            fw,
            *("nft", "-f", "-"),
            data=firewall_rules(app).encode(),
        )
        if app is not None:
            self.receipt["app_host"] = app[0]
            await command(
                "exec",
                "-d",
                fw,
                "/bin/gost",
                "-L",
                f"tcp://127.0.0.1:{app[1]}/{app[0]}:{app[1]}?so_mark={FORWARD_MARK}",
            )
        rules = (await command("exec", fw, "nft", "list", "ruleset")).decode()
        (self.path / "firewall.nft").write_text(rules)
        return fw

    async def _start_guest(self, fw: str) -> str:
        """Start the desktop inside the sidecar's network, seed its files, let it boot."""
        desktop = (
            (
                await self.create(
                    "desktop",
                    "create",
                    "--name",
                    self.name("desktop"),
                    *self._common_options(),
                    *_limits(
                        self.profile.memory_mb, self.profile.cpus, self.profile.pids
                    ),
                    *(
                        [
                            "--env",
                            f"DESKTOP_APP_URL=http://127.0.0.1:{self.app_port}/",
                        ]
                        if self.app_port is not None
                        else []
                    ),
                    "--network",
                    f"container:{fw}",
                    "--user",
                    "1000:1000",
                    "--tmpfs",
                    f"/tmp:rw,nosuid,nodev,noexec,size={self.profile.tmp_mb}m,mode=1777",
                    "--tmpfs",
                    f"/home/desktop:rw,nosuid,nodev,noexec,size={self.profile.home_mb}m,uid=1000,gid=1000,mode=700",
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
        if self.files is not None:
            # Before the password, which is what lets the guest start.
            await command(
                *("exec", "-i", desktop, "tar", "-xpf", "-", "-C"),
                "/workspace",
                data=tree_archive(self.files),
            )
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
        return desktop

    async def _wait_until_ready(self) -> None:
        """Poll the guest until its layout is the one the profile expects."""
        while True:
            try:
                ready = json.loads(
                    await self.executor.guest(
                        "/usr/bin/python3", "/opt/desktop/guest.py", "readiness"
                    )
                )
                self.receipt["ready"] = ready
                self.profile.check(ready)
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

    async def _check_observer(self, fw: str) -> None:
        """The published view needs the password and shows the right screen."""
        fw_info = json.loads(await command("inspect", fw))[0]
        port = int(fw_info["NetworkSettings"]["Ports"]["6080/tcp"][0]["HostPort"])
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

    async def _host_address(self, firewall: str) -> str:
        """The host's IPv4 address as Docker wrote it into the sidecar."""
        hosts = (await command("exec", firewall, "cat", "/etc/hosts")).decode()
        for line in hosts.splitlines():
            fields = line.split()
            if HOST_ALIAS in fields[1:] and ":" not in fields[0]:
                return fields[0]
        raise RuntimeError("Docker gave the sidecar no host address")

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

    async def freeze_and_grade(self, expected: bytes | Tree) -> dict[str, Any] | None:
        """bytes grades note.txt; a tree grades the whole workspace."""
        self.executor.stopped = True
        async with asyncio.timeout(30):
            async with self.executor.lock:
                return await self._freeze_and_grade(expected)

    async def _freeze_and_grade(self, expected: bytes | Tree) -> dict[str, Any] | None:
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
                        READ_FILE if isinstance(expected, bytes) else READ_TREE,
                    )
                )
                .decode()
                .strip()
            )
            self.receipt["resources"]["reader"]["id"] = reader
            self.persist()
            archive = await command(
                "start",
                "--attach",
                reader,
                cap=65536 if isinstance(expected, bytes) else MAX_TREE,
            )
            (self.path / "final-file.tar").write_bytes(archive)
            self.receipt["final_state_captured"] = True
            if isinstance(expected, bytes):
                result = grade_archive(archive, expected)
                (self.path / "final-note.txt").write_bytes(
                    result["content_utf8"].encode("utf-8")
                )
            else:
                result = grade_tree(archive, expected)
            self.receipt["final_state_captured"] = True
            self.receipt["grading_possible"] = True
            self.receipt["grade"] = result
        except DesktopCommandError as error:
            self.receipt["verification_error"] = type(error).__name__
        except ValueError as error:
            self.receipt["grade"] = {
                "pass": False,
                "source": "independent_host_bytes"
                if isinstance(expected, bytes)
                else "independent_host_tree",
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
