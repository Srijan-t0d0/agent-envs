import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from harness import browser_code_cli
from harness.loop import Message, Provider
from harness.openrouter import OpenRouterProvider


def test_requires_explicit_image_target_model_and_cost_approval() -> None:
    # Cost approval is mandatory even when the target, image, and model are explicit.
    args = [
        "task.txt",
        "--fixture",
        "synthetic-form",
        "--image",
        "sha256:" + "a" * 64,
        "--artifacts",
        "new",
        "--model",
        "verified",
    ]
    with pytest.raises(SystemExit) as error:
        browser_code_cli.parser().parse_args(args)
    assert error.value.code == 2
    parsed = browser_code_cli.parser().parse_args([*args, "--cost-approved"])
    assert parsed.action_limit == 30 and parsed.timeout == 120
    assert parsed.execution_timeout == 10 and parsed.provider_timeout == 30


def test_provider_key_stays_in_trusted_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # Use a synthetic key and stub the runner so no model or container is contacted.
    monkeypatch.setenv("OPENROUTER_API_KEY", "synthetic-cli-secret")
    task = tmp_path / "task.txt"
    task.write_text("synthetic instruction")
    image = "sha256:" + "a" * 64
    seen: list[str] = []

    async def run(
        provider: Provider,
        instruction: str,
        target: str,
        artifacts: Path,
        **kwargs: Any,
    ) -> Message:
        assert isinstance(provider, OpenRouterProvider)
        assert provider.model == "verified-model"
        assert provider.routing == {"only": ["verified-host"], "allow_fallbacks": False}
        assert instruction == task.read_text() and target == "synthetic-form"
        assert artifacts == tmp_path / "new"
        assert kwargs == {
            "image": image,
            "action_limit": 30,
            "timeout": 120,
            "provider_timeout": 30,
            "execution_timeout": 10,
        }
        seen.append(provider.http.headers["Authorization"])
        return {
            "stop_reason": "finish",
            "grade": None,
            "provider": "synthetic-cli-secret",
        }

    # Verify trusted provider configuration and redact the key from CLI output.
    monkeypatch.setattr(browser_code_cli, "run_browser_code", run)
    assert (
        asyncio.run(
            browser_code_cli.main(
                [
                    str(task),
                    "--fixture",
                    "synthetic-form",
                    "--image",
                    image,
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
    assert seen == ["Bearer synthetic-cli-secret"]
    assert json.loads(capsys.readouterr().out)["provider"] == "[REDACTED]"
