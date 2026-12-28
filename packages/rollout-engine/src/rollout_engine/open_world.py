"""Choose where an attempt's world runs: in a cluster if one is named, else in Docker."""

from pathlib import Path

from rollout_engine import docker_world, kubernetes_world
from rollout_engine.settings import ClusterSettings
from rollout_engine.task import Task
from rollout_engine.world import TaskWorld


def open_world(
    ident: str, task: Task, folder: Path, cluster: ClusterSettings | None
) -> TaskWorld:
    if cluster is None:
        return docker_world.DockerWorld(ident, task, folder)
    return kubernetes_world.KubernetesWorld(ident, task, folder, cluster)


async def remove_world(ident: str, cluster: ClusterSettings | None) -> list[str]:
    """Remove all that carries this attempt's name; return what is still there."""
    if cluster is None:
        return await docker_world.remove_everything(ident)
    return await kubernetes_world.remove_everything(ident, cluster)
