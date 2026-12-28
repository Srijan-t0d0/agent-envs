"""One attempt's own PostgreSQL container and the Chatter world inside it."""

import asyncio
import json
import uuid

from sqlalchemy.engine import URL

from chatter_rollout.processes import Processes, command, environment
from chatter_rollout.receipt import Message, Receipt
from harness.docker_cli import docker_command
from harness.errors import IsolationError

LABEL = "chatter.rollout"


async def container_ids(condition: str) -> list[str]:
    listing = await docker_command(
        "container", "ls", "-a", "-q", "--no-trunc", "--filter", condition
    )
    return listing.decode().split()


class Database:
    def __init__(
        self, receipt: Receipt, processes: Processes, image: str, timeout: float
    ) -> None:
        self.receipt = receipt
        self.processes = processes
        self.owner: str = receipt["attempt_id"]
        self.container: str = receipt["postgres"]["name"]
        self.name: str = receipt["database"]
        self.image = image
        self.timeout = timeout
        self.host = ""
        # The two database URLs, known once the container has a port.
        self.env: dict[str, str] | None = None

    @property
    def container_id(self) -> str | None:
        """None until Docker confirms that it created the container."""
        ident: str | None = self.receipt["postgres"]["id"]
        return ident

    @property
    def identity(self) -> str:
        """The best name we have for the container: its ID, or else its name."""
        return self.container_id or self.container

    async def start(self) -> None:
        password = uuid.uuid4().hex
        # Docker never pulls an image or attaches to a caller-owned database.
        created = await command(
            "docker",
            "create",
            "--pull",
            "never",
            "--name",
            self.container,
            "--label",
            f"{LABEL}={self.owner}",
            "--env",
            "POSTGRES_PASSWORD",
            "--publish",
            "127.0.0.1::5432",
            "--tmpfs",
            "/var/lib/postgresql:rw,size=512m",
            "--memory",
            "768m",
            "--cpus",
            "1",
            "--pids-limit",
            "128",
            self.image,
            env={**environment(), "POSTGRES_PASSWORD": password},
            timeout=15,
        )
        self.receipt["postgres"]["id"] = created.decode().strip()
        self.receipt.save()
        await docker_command("start", self.container)
        network = json.loads(await docker_command("inspect", self.container))[0][
            "NetworkSettings"
        ]
        self.host = network["Networks"]["bridge"]["IPAddress"]
        url = URL.create(
            "postgresql+psycopg",
            username="postgres",
            password=password,
            host="127.0.0.1",
            port=int(network["Ports"]["5432/tcp"][0]["HostPort"]),
            database=self.name,
        )
        self.env = {
            **environment(),
            "CHATTER_ADMIN_URL": url.set(database="postgres").render_as_string(
                hide_password=False
            ),
            "CHATTER_WORLD_URL": url.render_as_string(hide_password=False),
        }
        await self._wait_until_ready()

    async def _wait_until_ready(self) -> None:
        check = ("pg_isready", "-h", "127.0.0.1", "-U", "postgres")
        while True:
            try:
                await docker_command("exec", self.container, *check, timeout=2)
                return
            except IsolationError:
                await asyncio.sleep(0.05)

    async def _run(self, action: str, *args: str) -> bytes:
        assert self.env is not None
        return await self.processes.run(
            "db",
            "chatter_rollout.db",
            action,
            *args,
            "--database",
            self.name,
            env=self.env,
            timeout=self.timeout,
        )

    async def create_world(self) -> None:
        await self._run("create")

    async def apply_setup(self, setup: str) -> None:
        await self._run("setup", "--setup", setup)

    async def snapshot(self) -> Message:
        state = json.loads(await self._run("snapshot"))
        if not isinstance(state, dict):
            raise TypeError("Snapshot must be a JSON object")
        return state

    async def drop_world(self) -> None:
        await self._run("drop")

    async def remove_container(self, *, fail: bool = False) -> list[str]:
        """Remove the container and return any that remain under this attempt's label.

        Its name, label, image and ID must all match: a name alone is never
        permission to delete. fail injects a cleanup failure for tests.
        """
        found = await container_ids(f"name=^/{self.container}$")
        if found:
            details = json.loads(await docker_command("inspect", *found))[0]
            if (
                details["Name"] != f"/{self.container}"
                or details["Config"]["Labels"].get(LABEL) != self.owner
                or details["Image"] != self.image
                or self.container_id not in (None, details["Id"])
            ):
                raise RuntimeError(
                    "Resource identity mismatch; operator attention required"
                )
            if fail:
                raise RuntimeError("Injected cleanup failure")
            await docker_command("rm", "--force", "--volumes", details["Id"])
        return await container_ids(f"label={LABEL}={self.owner}")
