"""Stopping a program must stop everything it started, and only that."""

import asyncio
import os
import sys
from pathlib import Path

import pytest

from rollout_engine.processes import Processes, environment, group_gone
from rollout_engine.receipt import Receipt
from rollout_engine.recovery import stop_recorded_process

IDENT = "a" * 32


def processes(path: Path) -> Processes:
    return Processes(
        Receipt(path / "attempt.json", {"attempt_id": IDENT, "processes": {}})
    )


def test_a_program_must_carry_the_attempt_id(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="attempt id"):
        asyncio.run(processes(tmp_path).start("agent", "sleep", "60"))


def test_programs_get_the_name_of_a_login_but_no_keys(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AWS_PROFILE", "rollout")
    for name in ("AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN", "OPENROUTER_API_KEY"):
        monkeypatch.setenv(name, "secret")
    assert environment()["AWS_PROFILE"] == "rollout"
    assert "secret" not in environment().values()


def test_an_interrupted_run_stops_the_children_too(tmp_path: Path) -> None:
    async def check() -> None:
        owned = processes(tmp_path)
        script = f"sleep 60 & echo $! > {tmp_path}/child; wait  # {IDENT}"
        with pytest.raises(TimeoutError):
            await owned.run("agent", "sh", "-c", script, timeout=0.5)
        child = int((tmp_path / "child").read_text())
        with pytest.raises(ProcessLookupError):
            os.kill(child, 0)
        assert owned.receipt["processes"]["agent"]["stopped"] is True

    asyncio.run(check())


@pytest.mark.parametrize("change", [{"start_time": "Mon Jan  1 00:00:00 2024"}, {}])
def test_recovery_stops_only_the_program_it_recorded(
    tmp_path: Path, change: dict[str, str]
) -> None:
    async def check() -> None:
        owned = processes(tmp_path)
        program = await owned.start(
            "agent", sys.executable, "-c", "import time; time.sleep(60)", IDENT
        )
        record = owned.receipt["processes"]["agent"] | change
        waiting = asyncio.create_task(program.process.wait())
        try:
            if change:
                with pytest.raises(RuntimeError, match="another program"):
                    await stop_recorded_process(record, IDENT)
                assert not waiting.done()
            else:
                await stop_recorded_process(record, IDENT)
                await asyncio.wait_for(waiting, 5)
        finally:
            await program.stop()
            await group_gone(program.process.pid)

    asyncio.run(check())
