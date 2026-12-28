"""Give a cluster the images that this machine built.

A cluster cannot see this machine's images, so they go through a registry. An image is
named by its content there: the same image is sent once, and a name never changes.
"""

from pathlib import Path

from harness.desktop import command as docker
from rollout_engine.processes import spawn
from rollout_engine.world import BUILD_SECONDS

REPOSITORY = "rollout"


async def build_and_push(folder: Path, registry: str, log: Path) -> str:
    # Provenance holds the time of the build, so it would give every build a new name.
    built = await docker(
        *("build", "--quiet", "--provenance=false", str(folder)), timeout=BUILD_SECONDS
    )
    return await push(built.decode().strip(), registry, log)


async def push(image: str, registry: str, log: Path) -> str:
    """Send an image that is already on this machine; return its name in the registry."""
    ident = (await docker("image", "inspect", "--format", "{{.Id}}", image)).decode()
    name = f"{registry}/{REPOSITORY}:{ident.strip().removeprefix('sha256:')}"
    await docker("tag", image, name)
    pushing = await spawn("docker", "push", name, log=log)
    try:
        if await pushing.process.wait() != 0:
            raise RuntimeError(f"could not push {image}; see {log.name}")
    finally:
        await pushing.stop()
    return name
