"""A world in a Kubernetes cluster: one namespace, with one pod for each service."""

import asyncio
import io
import json
import logging
import posixpath
import secrets
import shutil
import tarfile
import tempfile
from collections.abc import AsyncGenerator, Callable, Iterable
from contextlib import (
    AbstractAsyncContextManager,
    asynccontextmanager,
    nullcontext,
)
from dataclasses import asdict
from pathlib import Path

from harness import desktop_server
from harness.desktop import RunInside
from harness.desktop import command as docker
from harness.desktop_client import desktop_server_opened
from rollout_engine import images, manifests
from rollout_engine.cluster import Cluster
from rollout_engine.compose import compose_arguments, save_base
from rollout_engine.evidence.json_lines import append_record
from rollout_engine.evidence.steps import Step, step_timed
from rollout_engine.processes import Processes
from rollout_engine.settings import ClusterSettings
from rollout_engine.task import MAIN, Task
from rollout_engine.world import (
    HOOK_SECONDS,
    START_SECONDS,
    TaskWorld,
    project_name,
    read_reward,
)

logger = logging.getLogger(__name__)

GRADER = "grader"
DESKTOP_COMMAND = "harness.desktop_trial"  # what a desktop's container runs
COPY_SECONDS = 60
# What an attempt may need on top of the task's own limits, before its pods are ended.
SPARE_SECONDS = 1800


class KubernetesWorld(TaskWorld):
    def __init__(
        self, ident: str, task: Task, folder: Path, settings: ClusterSettings
    ) -> None:
        super().__init__(ident, task, folder)
        self.registry = settings.registry
        self.services: list[str] = []
        self.cluster = Cluster(settings, self.project)
        self.longest_seconds = (
            task.agent_timeout + task.verifier_timeout + SPARE_SECONDS
        )

    @property
    def push_log(self) -> Path:
        return self.folder / "logs" / "push.txt"

    async def start(self, processes: Processes) -> None:
        self.push_log.parent.mkdir(exist_ok=True)
        compose = await self._read_compose()
        services = compose["services"]
        manifests.refuse_untranslated(services)
        await self._check_process_limits(services)
        policies = manifests.network_policies(compose.get("networks") or {})
        access = self.cluster.settings.desktop_access
        if access != "exec" and DESKTOP_COMMAND in (services[MAIN]["command"] or []):
            services[MAIN]["environment"] = {
                **(services[MAIN].get("environment") or {}),
                desktop_server.PASSWORD_NAME: secrets.token_urlsafe(32),
            }
            if access != "forward":
                policies.append(manifests.desktop_server_policy(MAIN, access))
        with step_timed(self.folder, Step.PUSH_IMAGES):
            image_names = await self._push_images(services)
        async with asyncio.timeout(START_SECONDS):
            with step_timed(self.folder, Step.CREATE_PODS):
                await self.cluster.create(manifests.namespace(self.ident))
                # The rules come first, so no pod is ever without them.
                await self.cluster.create(
                    *policies,
                    *(manifests.host_name(name) for name in services),
                )
            try:
                await self._start_pods(services, image_names)
            except Exception:
                await self.save_logs()
                raise

    async def _check_process_limits(self, services: manifests.Manifest) -> None:
        """A pod cannot have a limit of its own: its machine sets one for every pod."""
        wanted = [limit for s in services.values() if (limit := s.get("pids_limit"))]
        if not wanted:
            return
        for machine, limit in (await self.cluster.read_process_limits()).items():
            if not 0 < limit <= min(wanted):
                raise ValueError(
                    f"{machine} allows a pod {limit} processes, not {min(wanted)}: "
                    "set podPidsLimit in its kubelet"
                )

    async def _read_compose(self) -> manifests.Manifest:
        """Compose itself reads the task's file, so its short forms need no parser here."""
        save_base(self.task, self.folder)
        arguments = compose_arguments(self.project, self.task.path, self.folder)
        compose: manifests.Manifest = json.loads(
            await docker(*arguments, "config", "--format", "json")
        )
        return compose

    async def _push_images(self, services: manifests.Manifest) -> dict[str, str]:
        names = {
            image: await images.push(image, self.registry, self.push_log)
            for image in sorted(
                {service["image"] for name, service in services.items() if name != MAIN}
            )
        }
        agent_image = await images.build_and_push(
            self.task.path / "environment", self.registry, self.push_log
        )
        return {
            name: agent_image if name == MAIN else names[service["image"]]
            for name, service in services.items()
        }

    async def _start_pods(
        self, services: manifests.Manifest, image_names: dict[str, str]
    ) -> None:
        for name in manifests.start_order(services):
            if needed := services[name].get("depends_on"):
                await self._wait_until_healthy(needed)
            pod = manifests.pod(
                self.ident,
                name,
                services[name],
                image_names[name],
                self.longest_seconds,
            )
            with step_timed(self.folder, Step.CREATE_PODS):
                await self.cluster.create(pod)
        await self._wait_until_healthy(services)
        for name in services:
            await self._record_pod_times(name)
        self.services = sorted(services)

    async def _wait_until_healthy(self, services: Iterable[str]) -> None:
        with step_timed(self.folder, Step.WAIT_UNTIL_HEALTHY):
            for name in services:
                await self.cluster.wait_until_ready(name)

    async def _record_pod_times(self, name: str) -> None:
        try:
            times = await self.cluster.read_pod_times(name)
            append_record(self.folder / "pods.jsonl", pod=name, **asdict(times))
        except Exception as error:  # noqa: BLE001 - a missing measurement is no failure
            logger.warning("No times of pod %s: %s", name, type(error).__name__)

    async def list_services(self) -> list[str]:
        return self.services

    async def run_inside(
        self, service: str, *command: str, output: Path, env: dict[str, str]
    ) -> int:
        # A command line is visible in the cluster, so values are sent as input.
        read_values = 'for n in $NAMES; do IFS= read -r v; export "$n=$v"; done; '
        started = [
            *("env", f"NAMES={' '.join(env)}", "sh", "-c"),
            *(read_values + 'unset n v; exec "$@"', "sh", *command),
        ]
        values = "".join(f"{value}\n" for value in env.values()).encode()
        with output.open("wb", buffering=0) as stream:
            return await self.cluster.run(
                *(service, *(started if env else command)),
                data=values,
                write=stream.write,
                write_error=stream.write,
            )

    async def stream_inside(
        self, service: str, *command: str, write: Callable[[bytes], object]
    ) -> int:
        return await self.cluster.run(
            *(service, *command), write=write, write_error=lambda data: None
        )

    async def run_checked(
        self, service: str, *command: str, data: bytes = b"", timeout: float
    ) -> bytes:
        if data:
            # The input cannot be closed, so say how much of it there is.
            command = ("sh", "-c", f'head -c {len(data)} | "$@"', "sh", *command)
        output, errors = io.BytesIO(), io.BytesIO()
        async with asyncio.timeout(timeout):
            code = await self.cluster.run(
                *(service, *command),
                data=data,
                write=output.write,
                write_error=errors.write,
            )
        if code != 0:
            message = errors.getvalue().decode(errors="replace")[:300]
            raise RuntimeError(f"{command[0]} failed in {service}: {message}")
        return output.getvalue()

    def service_opened(
        self, service: str, port: int
    ) -> AbstractAsyncContextManager[str]:
        return self.cluster.port_forwarded(service, port)

    @asynccontextmanager
    async def desktop_opened(self) -> AsyncGenerator[RunInside]:
        """How the agent runs a program on the desktop, as the settings say."""
        access = self.cluster.settings.desktop_access
        if access == "exec":
            yield self.run_checked
            return
        port = desktop_server.PORT
        address, password = await self.cluster.read_pod_value(
            MAIN, desktop_server.PASSWORD_NAME
        )
        async with (
            (
                self.cluster.port_forwarded(MAIN, port)
                if access == "forward"
                else nullcontext(f"http://{address}:{port}")
            ) as url,
            desktop_server_opened(url, password) as run_inside,
        ):
            yield run_inside

    async def _run_hook(self, service: str, command: str) -> None:
        await self.run_checked(service, "sh", "-c", command, timeout=HOOK_SECONDS)

    # Kubernetes has no copy of its own: files travel as a tar through a program's
    # input and output, which is also how "kubectl cp" does it.

    async def copy_in(self, service: str, source: Path, target: str) -> None:
        await self._copy_all_in(service, {target: source})

    async def _copy_all_in(self, service: str, sources: dict[str, Path]) -> None:
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w") as archive:
            for target, source in sources.items():
                archive.add(source, target.strip("/"))
        data = buffer.getvalue()
        unpack = ("tar", "-xf", "-", "-C", "/", "--no-same-owner")
        await self.run_checked(service, *unpack, data=data, timeout=COPY_SECONDS)

    async def copy_out(self, service: str, source: str, target: Path) -> None:
        parent, name = posixpath.split(posixpath.normpath(source))
        data = await self.run_checked(
            *(service, "tar", "-cf", "-", "-C", parent, name), timeout=COPY_SECONDS
        )
        with tempfile.TemporaryDirectory(suffix=".tmp", dir=self.folder) as unpacked:
            with tarfile.open(fileobj=io.BytesIO(data)) as archive:
                # The agent may have made this archive: nothing may land outside.
                archive.extractall(unpacked, filter="data")
            found = Path(unpacked) / name
            if found.is_dir():
                shutil.copytree(found, target, symlinks=True, dirs_exist_ok=True)
            else:
                shutil.copy2(found, target, follow_symlinks=False)

    async def is_agent_container_running(self) -> bool:
        return await self.cluster.is_running(MAIN)

    async def stop_agent_container(self) -> None:
        async with asyncio.timeout(60):
            await self.cluster.delete_pod(MAIN)

    async def grade(self, processes: Processes) -> tuple[float | None, str]:
        image = await images.build_and_push(
            self.task.path / "tests", self.registry, self.push_log
        )
        waiting = {"entrypoint": ["sleep", "infinity"]}
        # It is in no network, so the rules of the namespace close it off.
        await self.cluster.create(
            manifests.pod(self.ident, GRADER, waiting, image, self.longest_seconds)
        )
        async with asyncio.timeout(START_SECONDS):
            await self.cluster.wait_until_ready(GRADER)
        await self._record_pod_times(GRADER)
        await self._copy_all_in(
            GRADER,
            {
                artifact.source: self.saved(artifact)
                for artifact in self.task.artifacts
                if self.saved(artifact).exists()
            },
        )
        async with asyncio.timeout(self.task.verifier_timeout):
            code = await self.run_inside(
                *(GRADER, "bash", "/tests/test.sh"),
                output=self.folder / "logs" / "grader.txt",
                env={},
            )
        folder = self.folder / "verifier"
        folder.mkdir(exist_ok=True)
        if code != 0:
            return None, f"the tests exited with status {code}"
        await self.copy_out(GRADER, "/logs/verifier", folder)
        return read_reward(folder)

    async def save_logs(self) -> None:
        (self.folder / "containers.log").write_text(await self.cluster.describe())


async def remove_everything(ident: str, settings: ClusterSettings) -> list[str]:
    """Remove the attempt's namespace, and with it everything the attempt created."""
    name = project_name(ident)
    try:
        async with asyncio.timeout(90):
            # Connecting may run a program that logs in, which would hold up the others.
            cluster = await asyncio.to_thread(Cluster, settings, name)
            await cluster.delete_namespace(ident)
    except TimeoutError:
        return [f"namespace {name}"]
    return []
