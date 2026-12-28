import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from harness.openrouter import OpenRouterProvider
from harness.provider import Message, Provider
from harness.visual_cli import main, parser


def test_cli_requires_explicit_target_model_and_cost_acknowledgement() -> None:
    # Explicit target and model do not bypass the required cost acknowledgement.
    args = [
        "task.txt",
        "--approved-url",
        "http://127.0.0.1/",
        "--artifacts",
        "new",
        "--model",
        "verified",
    ]
    with pytest.raises(SystemExit) as error:
        parser().parse_args(args)
    assert error.value.code == 2
    parsed = parser().parse_args([*args, "--cost-approved"])
    assert parsed.action_limit == 30 and parsed.timeout == 120
    assert parsed.provider_timeout == 30 and parsed.operation_timeout == 5


def test_openai_selection(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("playwright")
    from harness import visual
    from harness.openai import OpenAIProvider

    task = tmp_path / "task"
    task.write_text("task")
    args = [
        str(task),
        "--approved-url",
        "http://127.0.0.1/",
        "--artifacts",
        str(tmp_path / "out"),
        "--model",
        "gpt-6-luna",
        "--provider",
        "openai",
        "--cost-approved",
    ]
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(SystemExit, match="OPENAI_API_KEY"):
        asyncio.run(main(args))
    with pytest.raises(SystemExit, match="--only"):
        asyncio.run(main([*args, "--only", "host"]))
    monkeypatch.setenv("OPENAI_API_KEY", "openai-test-key")

    async def run(provider: Provider, *args: Any, **kwargs: Any) -> Message:
        assert isinstance(provider, OpenAIProvider)
        assert str(provider.http.base_url) == "https://api.openai.com/v1/"
        assert provider.http.headers["Authorization"] == "Bearer openai-test-key"
        assert provider.routing is None
        return {"stop_reason": "done"}

    monkeypatch.setattr(visual, "run_visual", run)
    assert asyncio.run(main(args)) == 0


def test_explicit_cli_uses_existing_provider_without_mcp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    pytest.importorskip("playwright")
    from harness import visual

    # Stub the visual runner and use a synthetic key to avoid real provider calls.
    task = tmp_path / "task.txt"
    task.write_text("synthetic instruction")
    monkeypatch.setenv("OPENROUTER_API_KEY", "synthetic-secret-key")
    seen: list[str] = []

    async def run(
        provider: Provider, instruction: str, url: str, artifacts: Path, **kwargs: Any
    ) -> Message:
        assert isinstance(provider, OpenRouterProvider)
        assert provider.model == "verified-model"
        assert provider.routing == {"only": ["verified-host"], "allow_fallbacks": False}
        assert instruction == task.read_text()
        assert artifacts == tmp_path / "new"
        assert kwargs == {
            "action_limit": 30,
            "timeout": 120,
            "provider_timeout": 30,
            "operation_timeout": 5,
        }
        seen.append(url)
        return {
            "stop_reason": "done",
            "grade": None,
            "provider": "synthetic-secret-key",
        }

    # Check routing and defaults while ensuring the CLI redacts returned secrets.
    monkeypatch.setattr(visual, "run_visual", run)
    assert (
        asyncio.run(
            main(
                [
                    str(task),
                    "--approved-url",
                    "http://127.0.0.1/",
                    "--artifacts",
                    str(tmp_path / "new"),
                    "--model",
                    "verified-model",
                    "--only",
                    "verified-host",
                    "--cost-approved",
                ]
            )
        )
        == 0
    )
    assert seen == ["http://127.0.0.1/"]
    assert json.loads(capsys.readouterr().out)["provider"] == "[REDACTED]"
