"""Offline isolation checks: a fake guest and firewall report what the probes saw."""

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from harness import desktop_isolation, desktop_runtime
from harness.code_container import IsolationError

CONFINED: dict[str, Any] = {
    "uid": 1000,
    "status": {"CapEff": "0" * 16, "NoNewPrivs": "1", "Seccomp": "2"},
    "cgroup": {
        "memory.max": str(256 * 1024 * 1024),
        "memory.swap.max": "0",
        "pids.max": "128",
        "cpu.max": "50000 100000",
    },
}


def check(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    changes: dict[str, Any] | None = None,
    reachable: str | None = None,
    counted: bool = True,
    open_observer: bool = False,
) -> desktop_runtime.Desktop:
    desktop = desktop_runtime.Desktop(
        tmp_path, "sha256:" + "a" * 64, "sha256:" + "b" * 64
    )
    desktop.path.mkdir()
    desktop.receipt["observer_url"] = "http://127.0.0.1:1/vnc.html"
    dropped = 0

    async def guest(*args: str, data: bytes | None = None) -> bytes:
        nonlocal dropped
        if args[0] == "/bin/cat":
            return b"{}"
        network = {}
        if len(args) > 3:
            dropped += counted
            status = "REACHABLE" if args[3] == reachable else "TimeoutError"
            network[args[3]] = {"status": status}
        return json.dumps({**CONFINED, **(changes or {}), "network": network}).encode()

    async def command(*args: str, **kwargs: Any) -> bytes:
        if "-j" not in args:
            return b""
        expr = [{"counter": {"packets": dropped}}, {"drop": None}]
        rule = {"rule": {"chain": "output", "expr": expr}}
        return json.dumps({"nftables": [rule]}).encode()

    async def observer_auth(url: str, password: str | None) -> bool:
        return open_observer or password == desktop.password

    monkeypatch.setattr(desktop.executor, "guest", guest)
    monkeypatch.setattr(desktop_isolation, "command", command)
    monkeypatch.setattr(desktop_isolation, "observer_auth", observer_auth)
    asyncio.run(desktop_isolation.isolation(desktop))
    return desktop


def test_confined_desktop_is_marked_verified(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    desktop = check(tmp_path, monkeypatch)
    assert desktop.receipt["isolation_verified"] is True


@pytest.mark.parametrize(
    "fault",
    [
        {"reachable": "ipv4_tcp"},
        {"counted": False},
        {"open_observer": True},
        {"changes": {"uid": 0}},
        {"changes": {"status": {**CONFINED["status"], "Seccomp": "0"}}},
        {"changes": {"cgroup": {**CONFINED["cgroup"], "pids.max": "max"}}},
    ],
)
def test_unconfined_desktop_is_an_isolation_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fault: dict[str, Any]
) -> None:
    with pytest.raises(IsolationError):
        check(tmp_path, monkeypatch, **fault)
    (receipt,) = tmp_path.glob("*/isolation.json")
    assert not (receipt.parent / "attempt.json").exists()  # never marked verified
