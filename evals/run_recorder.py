"""Record each trial's stages, CPU and memory while a Harbor job runs.

    harbor run -c evals/jobs/gitea-qwen.yaml --plugin run_recorder:RunRecorder

Each trial folder gets two files, written as things happen so a run can be watched:

- progress.jsonl: when each stage started.
- resources.jsonl: once a second, the CPU time and memory of the trial's containers.

Only containers on the local Docker are measured. A browser on the host or in a
microVM is not.
"""

import asyncio
import json
import logging
import subprocess
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
from harbor.job import Job
from harbor.models.job.plugin import BaseJobPlugin
from harbor.models.job.result import JobResult
from harbor.trial.hooks import TrialEvent, TrialHookEvent

SECONDS_BETWEEN_SAMPLES = 1.0
COMPOSE_PROJECT = "com.docker.compose.project"
COMPOSE_SERVICE = "com.docker.compose.service"

logger = logging.getLogger(__name__)


class RunRecorder(BaseJobPlugin):
    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.active_trials: dict[str, ActiveTrial] = {}
        self.sampling: asyncio.Task[None] | None = None

    async def on_job_start(self, job: Job) -> None:
        for event in TrialEvent:
            job.add_hook(event, self._record_event)
        self.sampling = asyncio.create_task(self._sample_until_cancelled())

    async def on_job_end(self, job_result: JobResult) -> None:
        if self.sampling is not None:
            self.sampling.cancel()
            with suppress(asyncio.CancelledError):
                await self.sampling

    async def _record_event(self, hook: TrialHookEvent) -> None:
        folder = hook.config.trials_dir / hook.trial_name
        append_line(
            folder / "progress.jsonl",
            {"at": hook.timestamp.isoformat(), "event": hook.event.value},
        )
        if hook.event in {TrialEvent.END, TrialEvent.CANCEL}:
            self.active_trials.pop(hook.trial_name, None)
        elif hook.trial_name not in self.active_trials:
            runtime_root = hook.config.environment.kwargs.get("runtime_root")
            self.active_trials[hook.trial_name] = ActiveTrial(folder, runtime_root)

    async def _sample_until_cancelled(self) -> None:
        transport = httpx.AsyncHTTPTransport(uds=find_docker_socket())
        async with httpx.AsyncClient(
            transport=transport, base_url="http://docker", timeout=10
        ) as docker:
            while True:
                try:
                    await self._sample_once(docker)
                except (httpx.HTTPError, ValueError) as error:
                    logger.warning("Skipped a resource sample: %r", error)
                await asyncio.sleep(SECONDS_BETWEEN_SAMPLES)

    async def _sample_once(self, docker: httpx.AsyncClient) -> None:
        if not self.active_trials:
            return
        containers = (await docker.get("/containers/json")).raise_for_status().json()
        await asyncio.gather(
            *(
                trial.record_sample(docker, containers)
                for trial in list(self.active_trials.values())
            )
        )


class ActiveTrial:
    """One running trial, and how to tell which containers are its own."""

    def __init__(self, folder: Path, runtime_root: str | None) -> None:
        self.folder = folder
        self.runtime_root = Path(runtime_root) if runtime_root else None
        self.attempt_ids: set[str] = set()

    async def record_sample(
        self, docker: httpx.AsyncClient, containers: list[dict[str, Any]]
    ) -> None:
        self._find_attempt_ids()
        own_containers = {
            name: container["Id"]
            for container in containers
            if (name := self._name_own_container(container)) is not None
        }
        if not own_containers:
            return
        at = datetime.now(UTC).isoformat()
        usages = await asyncio.gather(
            *(read_usage(docker, ident) for ident in own_containers.values())
        )
        measured = {
            name: usage
            for name, usage in zip(own_containers, usages, strict=True)
            if usage is not None
        }
        if measured:
            append_line(
                self.folder / "resources.jsonl", {"at": at, "containers": measured}
            )

    def _name_own_container(self, container: dict[str, Any]) -> str | None:
        """A short name for this trial's container, or None for anybody else's."""
        labels = container["Labels"]
        project = labels.get(COMPOSE_PROJECT, "")
        if project.startswith(f"{self.folder.name.lower()}__"):
            service = str(labels.get(COMPOSE_SERVICE, "container"))
            return f"grader {service}" if "__verifier" in project else service
        for attempt_id in self.attempt_ids & set(labels.values()):
            name = str(container["Names"][0]).lstrip("/")
            return name.replace(attempt_id, "").strip("-_")
        return None

    def _find_attempt_ids(self) -> None:
        """Our desktop and Chatter worlds start their own containers, labelled with
        an attempt id. The attempt's trial.json says which trial it belongs to.
        """
        if self.runtime_root is None:
            return
        for record in self.runtime_root.glob("*/trial.json"):
            attempt = record.parent
            if attempt.name in self.attempt_ids or belongs_to(record, self.folder.name):
                self.attempt_ids.add(attempt.name)
                self.attempt_ids.update(
                    path.name for path in (attempt / "agent").glob("*") if path.is_dir()
                )


def belongs_to(record: Path, trial_name: str) -> bool:
    try:
        return bool(json.loads(record.read_text())["trial"] == trial_name)
    except (OSError, ValueError, KeyError):  # still being written, or removed
        return False


async def read_usage(docker: httpx.AsyncClient, ident: str) -> dict[str, float] | None:
    """CPU seconds since the container started, and memory in use now."""
    response = await docker.get(
        f"/containers/{ident}/stats", params={"stream": "false", "one-shot": "true"}
    )
    if not response.is_success:  # it stopped in the meantime
        return None
    stats = response.json()
    memory = stats.get("memory_stats") or {}
    if "usage" not in memory:
        return None
    # Like "docker stats": file cache the kernel can drop is not counted.
    droppable_cache = (memory.get("stats") or {}).get("inactive_file", 0)
    return {
        "cpu_seconds": stats["cpu_stats"]["cpu_usage"]["total_usage"] / 1e9,
        "memory_bytes": memory["usage"] - droppable_cache,
    }


def find_docker_socket() -> str:
    endpoint = subprocess.run(
        ["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    if not endpoint.startswith("unix://"):
        raise RuntimeError(f"RunRecorder needs a local Docker, not {endpoint}")
    return endpoint.removeprefix("unix://")


def append_line(path: Path, record: dict[str, Any]) -> None:
    if not path.parent.is_dir():  # Harbor removes a trial's folder before a retry
        return
    with path.open("a") as file:
        file.write(json.dumps(record) + "\n")
