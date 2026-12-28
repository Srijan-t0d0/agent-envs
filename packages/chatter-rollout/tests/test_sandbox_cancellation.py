import asyncio
from pathlib import Path
from typing import Any

from chatter_rollout import attempt, database
from chatter_rollout.options import AttemptOptions

IMAGE = "sha256:" + "a" * 64
IDENT = "b" * 32


def test_cancelled_attempt_still_recovers_sandbox(
    tmp_path: Path, monkeypatch: Any
) -> None:
    (tmp_path / "index.html").write_text("ok")
    started = asyncio.Event()
    cleaned: list[str] = []

    async def command(*args: str, **kwargs: Any) -> bytes:
        journal = tmp_path / "attempts" / IDENT / "code-sandbox.json"
        journal.write_text("{}")
        started.set()
        await asyncio.Event().wait()
        raise AssertionError("unreachable")

    async def recover(journal: Path, name: str, image: str) -> list[dict[str, Any]]:
        await asyncio.sleep(0)
        cleaned.append(name)
        return []

    async def docker(*args: str, **kwargs: Any) -> bytes:
        return b""

    monkeypatch.setattr(database, "command", command)
    monkeypatch.setattr(attempt, "recover_sandbox", recover)
    monkeypatch.setattr(database, "docker_command", docker)

    async def run() -> None:
        task = asyncio.create_task(
            attempt.run_attempt(
                AttemptOptions(
                    root=tmp_path / "attempts",
                    postgres_image=IMAGE,
                    frontend=tmp_path,
                    mode="browser_code",
                    code_image=IMAGE,
                    attempt_id=IDENT,
                )
            )
        )
        await started.wait()
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        else:
            raise AssertionError("cancellation was not propagated")

    asyncio.run(run())
    assert cleaned == [f"rollout-{IDENT}-code"]
