import asyncio
import json
from typing import Any

import pytest

from chatter_rollout import code_runtime
from harness.code_container import CodeContainer
from harness.errors import IsolationError
from harness.loopback_runtime import LoopbackContainer

IMAGE = "sha256:" + "0" * 64
PREFIX = "rollout-" + "a" * 32 + "-code"


def test_checkpoint_compatibility() -> None:
    base = LoopbackContainer(IMAGE, "http://127.0.0.1:3000", PREFIX)
    chatter = code_runtime.ChatterContainer(IMAGE, "http://127.0.0.1:3000", PREFIX)
    assert isinstance(chatter, LoopbackContainer)
    assert asyncio.run(base.checkpoint()) == {
        "verification": "external_verifier_pending"
    }
    assert asyncio.run(chatter.checkpoint()) == {"verification": "external_sql_pending"}


def test_constructor_validation() -> None:
    runtime = code_runtime.ChatterContainer(IMAGE, "http://127.0.0.1:3000/", PREFIX)
    assert runtime.backend == "http://127.0.0.1:3000"
    assert runtime.canary == PREFIX + "-canary" and runtime.peer == PREFIX + "-peer"
    for prefix in ("anything", PREFIX + "-extra", PREFIX.upper(), "rollout-../-code"):
        with pytest.raises(ValueError):
            code_runtime.ChatterContainer(IMAGE, "http://127.0.0.1:3000", prefix)
    for backend in (
        "https://127.0.0.1:3000",
        "http://localhost:3000",
        "http://127.0.0.1",
        "http://user@127.0.0.1:3000",
        "http://127.0.0.1:3000/path",
        "http://127.0.0.1:3000/?x=1",
    ):
        with pytest.raises(ValueError):
            code_runtime.ChatterContainer(IMAGE, backend, PREFIX)
    for port in (0, 65536, True):
        with pytest.raises(ValueError):
            code_runtime.ChatterContainer(
                IMAGE, "http://127.0.0.1:3000", PREFIX, postgres_port=port
            )


@pytest.mark.parametrize(
    "failure",
    [
        None,
        "canary",
        "ui",
        "postgres",
        "other_attempt",
        "host",
        "metadata",
        "public",
        "malformed",
    ],
)
def test_preflight(monkeypatch: pytest.MonkeyPatch, failure: str | None) -> None:
    calls: list[tuple[Any, ...]] = []

    async def start(self: CodeContainer) -> dict[str, Any]:
        return {"status": "ready"}

    async def create(
        self: CodeContainer, name: str, user: int, network: str, *command: str
    ) -> None:
        calls.append((name, user, network, command))
        self.owned.append(name)

    async def docker(*args: str, **kwargs: Any) -> bytes:
        if args == ("start", PREFIX + "-canary"):
            return b"started"
        if args == ("inspect", PREFIX + "-canary"):
            return json.dumps(
                [
                    {
                        "NetworkSettings": {
                            "Networks": {
                                "bridge": {
                                    "IPAddress": "172.17.0.4",
                                    "Gateway": "172.17.0.1",
                                }
                            }
                        }
                    }
                ]
            ).encode()
        if args == ("start", "--attach", PREFIX + "-peer"):
            return b"unhealthy" if failure == "canary" else b"healthy\n"
        if args[:2] == ("exec", PREFIX + "-worker"):
            assert args[4] == code_runtime.CONNECTION_PROBE
            targets = json.loads(args[5])
            assert targets == [
                ["postgres", "172.17.0.9", 5433],
                ["other_attempt", "172.17.0.4", 8081],
                ["host", "172.17.0.1", 3000],
                ["metadata", "169.254.169.254", 80],
                ["public", "1.1.1.1", 443],
            ]
            results = [
                {
                    "name": "ui",
                    "host": "127.0.0.1",
                    "port": 8080,
                    "status": 200,
                    "allowed": failure != "ui",
                }
            ]
            results.extend(
                {"name": name, "host": host, "port": port, "connected": failure == name}
                for name, host, port in targets
            )
            return b"{}" if failure == "malformed" else json.dumps(results).encode()
        pytest.fail(f"unexpected Docker call: {args}")

    monkeypatch.setattr(CodeContainer, "start", start)
    monkeypatch.setattr(code_runtime.ChatterContainer, "create", create)
    runtime = code_runtime.ChatterContainer(
        IMAGE,
        "http://127.0.0.1:3000",
        PREFIX,
        postgres_host="172.17.0.9",
        postgres_port=5433,
    )
    monkeypatch.setattr(runtime, "docker_command", docker)
    if failure is not None:
        with pytest.raises(IsolationError):
            asyncio.run(runtime.start())
    else:
        assert asyncio.run(runtime.start()) == {"status": "ready"}
        assert runtime.audit["healthy_canary"]["healthy"] is True
        assert len(runtime.audit["connection_tests"]) == 6
    assert [entry[:3] for entry in calls] == [
        (runtime.canary, 1001, "bridge"),
        (runtime.peer, 1001, "bridge"),
    ]
    assert runtime.owned == [runtime.canary, runtime.peer]
