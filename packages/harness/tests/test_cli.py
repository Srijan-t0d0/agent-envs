import json
import runpy
import sys
from contextlib import nullcontext
from functools import partial
from pathlib import Path
from types import SimpleNamespace

import httpx
import mcp
import pytest

import harness.tools_agent
from harness.openrouter import OpenRouterProvider, ProviderError


# Exercise successful and interrupted MCP CLI runs, with optional summary-file output.
@pytest.mark.parametrize("with_summary", [False, True])
@pytest.mark.parametrize("fail_after", [None, 0, 4])
def test_cli_totals(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    with_summary: bool,
    fail_after: int | None,
) -> None:
    # Mix complete and missing usage fields to check the existing MCP totals convention.
    usages = iter(
        [
            {
                "cost": 0.125,
                "prompt_tokens": 20,
                "completion_tokens": 7,
                "prompt_tokens_details": {"cached_tokens": 5},
            },
            {
                "cost": 0.25,
                "prompt_tokens": 30,
                "completion_tokens": 11,
                "prompt_tokens_details": {"cached_tokens": 9},
            },
            {"prompt_tokens_details": None},
            {},
        ]
    )

    # Fake HTTP responses keep this test offline while exercising the real provider adapter.
    def respond(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"role": "assistant", "content": "done"}}],
                "provider": "test-provider",
                "usage": next(usages),
            },
        )

    # Simulate a bounded number of model calls, then either return or raise a provider failure.
    async def run_episode(
        provider: OpenRouterProvider,
        client: object,
        task: str,
        *,
        log_path: Path,
        max_turns: int,
    ) -> SimpleNamespace:
        assert task == "test task"
        for _ in range(4 if fail_after is None else fail_after):
            await provider.complete([], [])
        if fail_after is not None:
            raise ProviderError("bad key or exhausted retries")
        return SimpleNamespace(stop="answer", turns=4, answer="done")

    # Isolate paths, credentials and clients so the CLI cannot contact a real model or MCP server.
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        partial(httpx.AsyncClient, transport=httpx.MockTransport(respond)),
    )
    monkeypatch.setattr(mcp, "Client", lambda url: nullcontext(object()))
    monkeypatch.setattr(harness.tools_agent, "run_episode", run_episode)
    task = tmp_path / "task.txt"
    task.write_text("test task")
    summary = tmp_path / "nested" / "reports" / "summary.json"
    argv = ["harness", str(task)]
    if with_summary:
        argv += ["--summary", str(summary)]
    monkeypatch.setattr(sys, "argv", argv)

    # Run the actual module entry point and inspect its process-style exit status and output.
    with pytest.raises(SystemExit) as exit_info:
        runpy.run_module("harness", run_name="__main__")
    assert exit_info.value.code == (0 if fail_after is None else 1)
    captured = capsys.readouterr()
    lines = captured.out.splitlines()
    totals = lines[0]
    assert json.loads(totals) == {
        "stop": "answer" if fail_after is None else "error",
        "turns": 0 if fail_after == 0 else 4,
        "cost_usd": 0 if fail_after == 0 else 0.375,
        "input_tokens": 0 if fail_after == 0 else 50,
        "cached_tokens": 0 if fail_after == 0 else 14,
        "output_tokens": 0 if fail_after == 0 else 18,
        "providers": ["test-provider"] * (0 if fail_after == 0 else 4),
        "error": None if fail_after is None else "bad key or exhausted retries",
        "failed_calls": [],
    }
    if fail_after is None:
        assert lines[1:] == ["answer: done"]
        assert captured.err == ""
    else:
        assert len(lines) == 1
        assert "model call failed: bad key or exhausted retries" in captured.err
    # The optional file must contain the same totals printed to stdout.
    if with_summary:
        assert summary.read_text() == totals + "\n"
    else:
        assert not summary.parent.exists()
