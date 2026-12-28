import asyncio
from pathlib import Path
from typing import Any

import pytest

from harness import desktop_cli, desktop_session
from harness.desktop_cli import parser


def test_runtime_commands_require_explicit_approval_and_images() -> None:
    base = [
        "check",
        "--image",
        "sha256:" + "a" * 64,
        "--firewall-image",
        "sha256:" + "b" * 64,
        "--artifacts",
        "fresh",
    ]
    with pytest.raises(SystemExit):
        parser().parse_args(base)
    args = parser().parse_args([*base, "--desktop-approved"])
    assert args.artifacts == Path("fresh")
    assert not hasattr(args, "model")


def test_check_fails_when_resource_audit_finds_a_residual(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def passing(*args: Any) -> dict[str, Any]:
        return {"pass": True}

    async def audit(*args: Any) -> dict[str, Any]:
        return {"no_owned_resources": False, "remaining": {"container": ["owned-id"]}}

    monkeypatch.setattr(desktop_cli, "acceptance", passing)
    monkeypatch.setattr(desktop_cli, "failure_checks", passing)
    monkeypatch.setattr(desktop_cli, "resource_audit", audit)
    assert (
        asyncio.run(
            desktop_cli.main(
                [
                    "check",
                    "--image",
                    "sha256:" + "a" * 64,
                    "--firewall-image",
                    "sha256:" + "b" * 64,
                    "--artifacts",
                    str(tmp_path / "fresh"),
                    "--desktop-approved",
                ]
            )
        )
        == 1
    )


def test_audit_ignores_attempts_running_beside_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mine, other = "a" * 32, "b" * 32
    (tmp_path / "nested" / mine).mkdir(parents=True)

    async def listed(kind: str, *args: str) -> bytes:
        return f"id1 {other}\n".encode() + (
            f"id2 {mine}\n".encode() if kind == "network" else b""
        )

    monkeypatch.setattr(desktop_session, "command", listed)
    result = asyncio.run(desktop_session.resource_audit(tmp_path))
    assert result["remaining"] == {"container": [], "network": ["id2"]}
    assert result["other_attempts_resources"] == 2
    assert result["no_owned_resources"] is False


def test_recovery_is_an_explicit_receipt_operation() -> None:
    args = parser().parse_args(["recover", "owned-attempt"])
    assert args.attempt == Path("owned-attempt")
