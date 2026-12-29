"""A Kubernetes cluster: one attempt's namespace, or all of it. Only this file uses the Kubernetes SDK.

The SDK waits on the network, so every call runs in a thread.
"""

import asyncio
import json
import logging
import re
import threading
import time
from collections import Counter, defaultdict
from collections.abc import AsyncGenerator, Awaitable, Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from dataclasses import asdict
from typing import Any

from kubernetes import client, config, dynamic
from kubernetes.stream import stream
from kubernetes.utils import parse_quantity as untyped_parse_quantity

from rollout_engine.cluster_state import (
    ClusterWarning,
    Machine,
    PodCounts,
    read_warning,
)
from rollout_engine.manifests import ATTEMPT_LABEL, Manifest
from rollout_engine.node_exporter import LoadMeter, MachineLoad
from rollout_engine.pod_times import PodTimes, read_pod_times
from rollout_engine.settings import ClusterSettings

logger = logging.getLogger(__name__)

STDOUT, STDERR = 1, 2
CALL_SECONDS = 30
READ_STATE_SECONDS = 5
# Both are named in infra/node-exporter.yaml.
EXPORTER = "node-exporter"
EXPORTER_URL = "http://127.0.0.1:9100/metrics"
# A hundred pods may start at once, and each is asked about this often.
POLL_SECONDS = 1
# These do not get better by waiting.
HOPELESS = {
    *("ErrImagePull", "ImagePullBackOff", "InvalidImageName"),
    *("CreateContainerConfigError", "CreateContainerError", "RunContainerError"),
}

parse_quantity: Any = untyped_parse_quantity  # Kubernetes' numbers, such as 16Gi


class Cluster:
    def __init__(self, settings: ClusterSettings, namespace: str) -> None:
        self.settings = settings
        self.namespace = namespace
        self.client = self._connect()
        # The SDK says every field may be missing, so its types only get in the way.
        self.core: Any = client.CoreV1Api(self.client)

    def _connect(self) -> Any:
        return config.new_client_from_config(  # type: ignore[no-untyped-call]
            config_file=self.settings.kubeconfig, context=self.settings.context
        )

    async def create(self, *manifests: Manifest) -> None:
        def create_all() -> None:
            api: Any = dynamic.DynamicClient(self.client)  # type: ignore[no-untyped-call]
            for manifest in manifests:
                resource = api.resources.get(
                    api_version=manifest["apiVersion"], kind=manifest["kind"]
                )
                namespace = self.namespace if resource.namespaced else None
                resource.create(
                    body=manifest, namespace=namespace, _request_timeout=CALL_SECONDS
                )

        await asyncio.to_thread(create_all)

    async def wait_until_ready(self, name: str) -> None:
        """Raise at once if the pod has ended or its image cannot be had."""
        while True:
            pod = await self._find(self.core.read_namespaced_pod, name, self.namespace)
            if pod is None:
                raise RuntimeError(f"pod {name} is gone")
            if pod.status.phase in {"Failed", "Succeeded"}:
                raise RuntimeError(f"pod {name} ended before it was ready")
            for container in pod.status.container_statuses or []:
                waiting = container.state.waiting
                if waiting is not None and waiting.reason in HOPELESS:
                    raise RuntimeError(f"pod {name}: {waiting.reason}")
            if any(
                condition.type == "Ready" and condition.status == "True"
                for condition in pod.status.conditions or []
            ):
                return
            await asyncio.sleep(POLL_SECONDS)

    async def read_process_limits(self) -> dict[str, int]:
        """How many processes each machine allows a pod; -1 is no limit."""

        def read() -> dict[str, int]:
            limits = {}
            for node in self.core.list_node(_request_timeout=CALL_SECONDS).items:
                name = node.metadata.name
                answer = self.core.connect_get_node_proxy_with_path(
                    *(name, "configz"),
                    _preload_content=False,
                    _request_timeout=CALL_SECONDS,
                )
                limits[name] = json.loads(answer.data)["kubeletconfig"]["podPidsLimit"]
            return limits

        return await asyncio.to_thread(read)

    async def read_pod_times(self, name: str) -> PodTimes:
        def read() -> PodTimes:
            pod = self.core.read_namespaced_pod(
                name, self.namespace, _request_timeout=CALL_SECONDS
            )
            events = self.core.list_namespaced_event(
                self.namespace,
                field_selector=f"involvedObject.uid={pod.metadata.uid}",
                _request_timeout=CALL_SECONDS,
            )
            return read_pod_times(pod, [event.message for event in events.items])

        return await asyncio.to_thread(read)

    async def read_pod_value(self, pod: str, name: str) -> tuple[str, str]:
        """The pod's address, and one value from its environment."""
        found = await self._find(self.core.read_namespaced_pod, pod, self.namespace)
        if found is None:
            raise RuntimeError(f"pod {pod} is gone")
        env = {item.name: item.value for item in found.spec.containers[0].env or []}
        return found.status.pod_ip, env[name]

    @asynccontextmanager
    async def port_forwarded(self, pod: str, port: int) -> AsyncGenerator[str]:
        """Reach a pod's port at the URL this gives, over one connection to the API."""
        options = ["--context", self.settings.context, "--namespace", self.namespace]
        if self.settings.kubeconfig:
            options += ["--kubeconfig", self.settings.kubeconfig]
        process = await asyncio.create_subprocess_exec(
            *("kubectl", *options, "port-forward", f"pod/{pod}", f":{port}"),
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        try:
            assert process.stdout is not None
            async with asyncio.timeout(CALL_SECONDS):
                line = (await process.stdout.readline()).decode()
            found = re.search(r"127\.0\.0\.1:(\d+)", line)
            if found is None:
                raise RuntimeError(f"kubectl could not forward a port of {pod}")
            # It prints a line for each connection, and stops if nobody reads them.
            reading = asyncio.create_task(process.stdout.read())
            try:
                yield f"http://127.0.0.1:{found[1]}"
            finally:
                reading.cancel()
        finally:
            if process.returncode is None:
                process.kill()
            await process.wait()

    async def is_running(self, name: str) -> bool:
        pod = await self._find(self.core.read_namespaced_pod, name, self.namespace)
        return (
            pod is not None
            and pod.status.phase == "Running"
            and pod.metadata.deletion_timestamp is None  # it is not being ended
        )

    async def delete_pod(self, name: str) -> None:
        """Return once it is gone, which the cluster says only when it has stopped."""
        await self._delete(
            self.core.delete_namespaced_pod,
            self.core.read_namespaced_pod,
            *(name, self.namespace),
        )

    async def delete_namespace(self, ident: str) -> None:
        """A name alone is never permission to delete: the label must match too."""
        found = await self._find(self.core.read_namespace, self.namespace)
        if found is None:
            return
        if (found.metadata.labels or {}).get(ATTEMPT_LABEL) != ident:
            raise RuntimeError("the namespace does not belong to this attempt")
        await self._delete(
            self.core.delete_namespace, self.core.read_namespace, self.namespace
        )

    async def _delete(self, delete: Any, read: Any, *names: str) -> None:
        await self._find(delete, *names)
        while await self._find(read, *names) is not None:
            await asyncio.sleep(POLL_SECONDS)

    async def _find(self, call: Any, *names: str) -> Any:
        """The answer, or None if there is no such thing."""
        try:
            return await asyncio.to_thread(call, *names, _request_timeout=CALL_SECONDS)
        except client.ApiException as error:
            if error.status == 404:
                return None
            raise

    async def run(
        self,
        pod: str,
        *command: str,
        data: bytes = b"",
        write: Callable[[bytes], object],
        write_error: Callable[[bytes], object],
    ) -> int:
        """Run a program in a pod and return its exit status.

        Interrupting this closes the connection. The program itself may go on until
        its pod is deleted.
        """
        interrupted = threading.Event()

        def run_to_end() -> int:
            # The SDK changes its client while it streams, so each run has its own.
            connection = stream(
                client.CoreV1Api(self._connect()).connect_get_namespaced_pod_exec,
                *(pod, self.namespace),
                command=list(command),
                stdin=bool(data),
                stdout=True,
                stderr=True,
                binary=True,
                _preload_content=False,
            )
            try:
                for start in range(0, len(data), 65536):
                    if interrupted.is_set():
                        raise InterruptedError
                    connection.write_stdin(data[start : start + 65536])
                while True:
                    connection.update(timeout=0.5)
                    write(connection.read_channel(STDOUT))
                    write_error(connection.read_channel(STDERR))
                    if not connection.is_open():
                        # Reading one channel also receives for the other, so the
                        # last output may have arrived after it was read above.
                        write(connection.read_channel(STDOUT))
                        write_error(connection.read_channel(STDERR))
                        break
                    if interrupted.is_set():
                        raise InterruptedError
                try:
                    return int(connection.returncode)
                except (KeyError, TypeError, ValueError) as error:
                    # No status came: the pod or the connection to it was lost.
                    raise ConnectionError(f"lost the program in {pod}") from error
            finally:
                connection.close()

        # Some programs run as long as the attempt. In the shared threads, a few of
        # them would leave no thread for anything else.
        own_thread = ThreadPoolExecutor(max_workers=1)
        running = asyncio.get_running_loop().run_in_executor(own_thread, run_to_end)
        own_thread.shutdown(wait=False)  # it ends with the program
        try:
            return await asyncio.shield(running)
        except asyncio.CancelledError:
            interrupted.set()
            await asyncio.gather(running, return_exceptions=True)
            raise

    async def describe(self) -> str:
        """What every pod printed, and what the cluster says happened to it."""

        def collect() -> str:
            parts = []
            for pod in self.core.list_namespaced_pod(self.namespace).items:
                name = pod.metadata.name
                try:
                    text = self.core.read_namespaced_pod_log(
                        name, self.namespace, tail_lines=2000
                    )
                except client.ApiException as error:
                    text = f"no log: {error.reason}"
                parts.append(f"== {name}: {pod.status.phase}\n{text}")
            events = self.core.list_namespaced_event(self.namespace).items
            lines = [
                f"{event.involved_object.name}: {event.reason}: {event.message}"
                for event in events
            ]
            return "\n".join([*parts, "== events", *lines]) + "\n"

        return await asyncio.to_thread(collect)


class NotInstalledError(Exception):
    pass


class ClusterReader:
    """Reads the whole cluster, for all attempts together.

    It has threads of its own, so it never takes one that an attempt is waiting for.
    Lists stay plain JSON: the SDK's objects take far longer to build, and with
    hundreds of pods that would hold up the engine.
    """

    def __init__(self, settings: ClusterSettings) -> None:
        self.settings = settings
        self.threads = ThreadPoolExecutor(max_workers=16, thread_name_prefix="monitor")
        self.connecting = threading.Lock()
        self.client: Any = None
        self.load_meters: defaultdict[str, LoadMeter] = defaultdict(LoadMeter)
        self.unread: set[str] = set()  # what could not be read the last time

    async def read_machines(self) -> list[Machine]:
        nodes, exporters = await asyncio.gather(
            self._get("/api/v1/nodes", resourceVersion="0"),
            self._read_or_none("node-exporter", self._find_exporters()),
        )
        return await asyncio.gather(
            *(
                self._read_machine(
                    node, (exporters or {}).get(node["metadata"]["name"])
                )
                for node in nodes["items"]
            )
        )

    async def _find_exporters(self) -> dict[str, str]:
        """The name of node-exporter's pod on each machine."""
        pods = await self._get(
            f"/api/v1/namespaces/{EXPORTER}/pods", resourceVersion="0"
        )
        if not pods["items"]:
            raise NotInstalledError
        return {
            pod["spec"]["nodeName"]: pod["metadata"]["name"]
            for pod in pods["items"]
            if pod["status"].get("phase") == "Running"
        }

    async def _read_machine(
        self, node: dict[str, Any], exporter: str | None
    ) -> Machine:
        name = node["metadata"]["name"]
        usage, load = await asyncio.gather(
            self._read_or_none(f"the kubelet of {name}", self._read_usage(name)),
            self._read_or_none(
                f"node-exporter on {name}", self._read_load(name, exporter)
            ),
        )
        usage = usage or {}
        used_nanocores = usage.get("cpu", {}).get("usageNanoCores")
        capacity = node["status"]["capacity"]
        return Machine(
            name=name,
            type=node["metadata"]["labels"].get("node.kubernetes.io/instance-type"),
            cpu_used_cores=None if used_nanocores is None else used_nanocores / 1e9,
            cpu_total_cores=float(parse_quantity(capacity["cpu"])),
            memory_used_bytes=usage.get("memory", {}).get("workingSetBytes"),
            memory_total_bytes=int(parse_quantity(capacity["memory"])),
            **asdict(load or MachineLoad()),
        )

    async def _read_usage(self, machine: str) -> dict[str, Any]:
        """The kubelet measures its machine, so the cluster needs no metrics-server."""
        summary = await self._get(
            f"/api/v1/nodes/{machine}/proxy/stats/summary", only_cpu_and_memory="true"
        )
        usage: dict[str, Any] = summary["node"]
        return usage

    async def _read_load(self, machine: str, exporter: str | None) -> MachineLoad:
        """node-exporter listens only inside its own pod, where no agent can reach it.

        The kubelet runs a program there with one plain request. The usual way to run
        one needs a new connection each time, and that has no time limit.
        """
        if exporter is None:
            return MachineLoad()
        text = await self._request(
            "POST",
            f"/api/v1/nodes/{machine}/proxy/run/{EXPORTER}/{exporter}/{EXPORTER}",
            cmd=f"wget -q -O - {EXPORTER_URL}",
        )
        return self.load_meters[machine].measure(text.decode(), time.monotonic())

    async def _read_or_none[T](self, source: str, reading: Awaitable[T]) -> T | None:
        """The rest still counts. A failure that goes on is logged only once."""
        try:
            value = await reading
        except Exception as error:  # noqa: BLE001 - a missing measurement is no failure
            if source not in self.unread:
                logger.warning("Cannot read %s: %s", source, type(error).__name__)
            self.unread.add(source)
            return None
        self.unread.discard(source)
        return value

    async def count_pods(self) -> PodCounts:
        pods = await self._get(
            "/api/v1/pods", labelSelector=ATTEMPT_LABEL, resourceVersion="0"
        )
        phases = Counter(pod["status"].get("phase") for pod in pods["items"])
        return PodCounts(pending=phases["Pending"], running=phases["Running"])

    async def list_warnings(self) -> list[ClusterWarning]:
        events = await self._get("/api/v1/events", fieldSelector="type=Warning")
        return [read_warning(event) for event in events["items"]]

    async def _get(self, path: str, **query: str) -> Any:
        return json.loads(await self._request("GET", path, **query))

    async def _request(self, method: str, path: str, **query: str) -> bytes:
        def request() -> bytes:
            api = self._connect_once()
            serialized = api.param_serialize(
                *(method, path),
                query_params=list(query.items()),
                auth_settings=["BearerToken"],
            )
            response = api.call_api(*serialized, _request_timeout=READ_STATE_SECONDS)
            body: bytes = response.read()
            if response.status != 200:
                raise client.ApiException(response.status, response.reason)
            return body

        return await asyncio.get_running_loop().run_in_executor(self.threads, request)

    def _connect_once(self) -> Any:
        """Connecting may run a program that logs in, so it is done in a thread."""
        with self.connecting:
            if self.client is None:
                # The next sample is the retry.
                once: Any = client.Configuration(retries=False)
                self.client = config.new_client_from_config(  # type: ignore[no-untyped-call]
                    config_file=self.settings.kubeconfig,
                    context=self.settings.context,
                    client_configuration=once,
                )
            return self.client
