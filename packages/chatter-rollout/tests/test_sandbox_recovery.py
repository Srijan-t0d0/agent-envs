import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from chatter_rollout import recovery

IMAGE = "sha256:" + "a" * 64
IDENT = "b" * 32
PREFIX = f"rollout-{IDENT}-code"


@pytest.mark.parametrize("failure", [None, "unknown", "stop"])
def test_sandbox_recovery_fails_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str | None
) -> None:
    path = tmp_path / "artifacts" / IDENT
    path.mkdir(parents=True)
    (path / "attempt.json").write_text(
        json.dumps(
            {
                "attempt_id": IDENT,
                "database": f"chatter_world_{IDENT}",
                "postgres": {
                    "name": f"chatter-rollout-{IDENT}-postgres",
                    "image": IMAGE,
                    "id": "pg",
                },
                "processes": {"execution": {"pid": 123}},
                "code_resources": {
                    "backend": "docker_sandbox",
                    "prefix": PREFIX,
                    "image": IMAGE,
                },
            }
        )
    )
    (path / "code-sandbox.json").write_text("{}")
    calls: list[str] = []

    async def stop(*args: Any) -> None:
        if failure == "stop":
            raise RuntimeError("unknown process")

    async def sandbox(journal: Path, name: str, image: str) -> list[dict[str, Any]]:
        assert (journal, name, image) == (path / "code-sandbox.json", PREFIX, IMAGE)
        calls.append("sandbox")
        return [{"resource": name, "type": "Unknown"}] if failure == "unknown" else []

    async def docker(*args: str, **kwargs: Any) -> bytes:
        calls.append("docker")
        return b""

    monkeypatch.setattr(recovery, "stop_recorded_process", stop)
    monkeypatch.setattr(recovery, "recover_sandbox", sandbox)
    monkeypatch.setattr(recovery, "docker_command", docker)
    result = asyncio.run(
        recovery.recover_attempt(
            tmp_path,
            {"id": IDENT, "config": {"postgres_image": IMAGE, "code_image": IMAGE}},
        )
    )
    assert calls[0] == "sandbox"
    assert result["writes_stopped"] is (failure is None)
    assert result["cleanup"]["status"] == "failed"
    assert "pg" in result["cleanup"]["residual"]
    assert result["cleanup"]["retention_reason"]
    if failure == "unknown":
        assert PREFIX in result["cleanup"]["residual"]
    assert "docker" not in calls


def test_missing_journal_after_executor_is_uncertain(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "artifacts" / IDENT
    path.mkdir(parents=True)
    (path / "attempt.json").write_text(
        json.dumps(
            {
                "attempt_id": IDENT,
                "database": f"chatter_world_{IDENT}",
                "postgres": {
                    "name": f"chatter-rollout-{IDENT}-postgres",
                    "image": IMAGE,
                    "id": "pg",
                },
                "processes": {"execution": {"stopped": True}},
                "code_resources": {
                    "backend": "docker_sandbox",
                    "prefix": PREFIX,
                    "image": IMAGE,
                },
            }
        )
    )

    async def forbidden(*args: Any, **kwargs: Any) -> bytes:
        pytest.fail("must not use host Docker on uncertain sandbox identity")

    monkeypatch.setattr(recovery, "docker_command", forbidden)
    result = asyncio.run(
        recovery.recover_attempt(
            tmp_path,
            {"id": IDENT, "config": {"postgres_image": IMAGE, "code_image": IMAGE}},
        )
    )
    assert result["writes_stopped"] is False
    assert result["cleanup"]["residual"] == [PREFIX, "pg"]


@pytest.mark.parametrize(
    "state,baseline,final,stop_failure,removed",
    [
        ("execution", False, False, False, False),
        ("setup", True, False, False, False),
        ("setup", False, False, False, True),
        ("execution", False, True, False, True),
        ("execution", False, True, True, False),
        ("execution", False, "invalid", False, False),
    ],
)
def test_recovery_retains_protected_world_without_safe_final_state(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    state: str,
    baseline: bool,
    final: bool | str,
    stop_failure: bool,
    removed: bool,
) -> None:
    path = tmp_path / "artifacts" / IDENT
    path.mkdir(parents=True)
    name = f"chatter-rollout-{IDENT}-postgres"
    (path / "attempt.json").write_text(
        json.dumps(
            {
                "attempt_id": IDENT,
                "database": f"chatter_world_{IDENT}",
                "postgres": {"name": name, "image": IMAGE, "id": "pg"},
                "state": state,
                "processes": {"app": {"pid": 123}},
            }
        )
    )
    if baseline:
        (path / "baseline.json").write_text("{}")
    if final:
        (path / "final-state.json").write_text("{}" if final is True else str(final))
    calls: list[tuple[str, ...]] = []

    async def stop(*args: Any) -> None:
        if stop_failure:
            raise RuntimeError("stop uncertain")

    async def docker(*args: str, **kwargs: Any) -> bytes:
        calls.append(args)
        if args[0] == "inspect":
            return json.dumps(
                [
                    {
                        "Name": "/" + name,
                        "Id": "pg",
                        "Image": IMAGE,
                        "Config": {"Labels": {"chatter.rollout": IDENT}},
                    }
                ]
            ).encode()
        if args[0] == "container" and f"name=^/{name}$" in args:
            return b"pg"
        return b""

    monkeypatch.setattr(recovery, "stop_recorded_process", stop)
    monkeypatch.setattr(recovery, "docker_command", docker)
    result = asyncio.run(
        recovery.recover_attempt(
            tmp_path, {"id": IDENT, "config": {"postgres_image": IMAGE}}
        )
    )
    assert any(call[0] == "rm" for call in calls) is removed
    if not removed:
        assert result["cleanup"]["status"] == "failed"
        assert "pg" in result["cleanup"]["residual"]
        assert result["cleanup"]["retention_reason"]
    else:
        assert result["cleanup"]["status"] == "complete"


def test_legacy_receipt_uses_host_docker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "artifacts" / IDENT
    path.mkdir(parents=True)
    (path / "attempt.json").write_text(
        json.dumps(
            {
                "attempt_id": IDENT,
                "database": f"chatter_world_{IDENT}",
                "postgres": {
                    "name": f"chatter-rollout-{IDENT}-postgres",
                    "image": IMAGE,
                    "id": "pg",
                },
                "processes": {},
                "code_resources": {"prefix": PREFIX, "image": IMAGE},
            }
        )
    )
    calls: list[tuple[str, ...]] = []

    async def docker(*args: str, **kwargs: Any) -> bytes:
        calls.append(args)
        return b""

    async def forbidden(*args: Any) -> list[dict[str, Any]]:
        pytest.fail("legacy cleanup must not invoke sandbox recovery")

    monkeypatch.setattr(recovery, "docker_command", docker)
    monkeypatch.setattr(recovery, "recover_sandbox", forbidden)
    result = asyncio.run(
        recovery.recover_attempt(
            tmp_path,
            {"id": IDENT, "config": {"postgres_image": IMAGE, "code_image": IMAGE}},
        )
    )
    assert result["cleanup"]["status"] == "complete"
    assert any(f"label=harness.attempt={PREFIX}" in call for call in calls)
