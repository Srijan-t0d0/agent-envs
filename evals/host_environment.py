"""Base for Harbor environments whose world runs on this host, not in a shell sandbox.

One owned attempt runs beside the trial. start() waits until its world is ready and
the attempt then waits for release, which comes only once Harbor's agent has ended.
Harbor's fixed commands are the only ones accepted. A task's test.sh and solve.sh
run only if they match the task's own files byte for byte, with a time limit.
"""

import asyncio
import os
import shutil
import signal
from abc import abstractmethod
from pathlib import Path
from typing import Any

from harbor.environments.base import BaseEnvironment, ExecResult

SOLVE = "/solution/solve.sh"
ORACLE_LOG = "/logs/agent/oracle.txt"
ORACLE_CHMOD = f"chmod +x {SOLVE}"
ORACLE_RUN = f"({SOLVE}) > {ORACLE_LOG} 2>&1"
TEST_CHMOD = "chmod +x /tests/test.sh"
TEST_RUN = "(/tests/test.sh) > /logs/verifier/test-stdout.txt 2>&1"
REWARD_CLEAR = "rm -f -- /logs/verifier/reward.txt /logs/verifier/reward.json"
SCRIPT_TIMEOUT = 120


class InfrastructureError(Exception):
    """The attempt says nothing about the model; jobs retry it by this type name."""


class HostEnvironment(BaseEnvironment):
    solution: bytes | None = None  # the task's verified solve.sh
    verifier: bytes | None = None  # the task's verified test.sh
    attempt: asyncio.Task[dict[str, Any]] | None = None

    def __init__(self, *args, **kwargs):
        self.ready = asyncio.Event()
        self.release = asyncio.Event()
        super().__init__(*args, **kwargs)

    @abstractmethod
    async def run_solution(self, timeout_sec: int | None) -> int:
        """Run the verified solve.sh against the live world; return its exit code."""

    @abstractmethod
    def grading_env(self, result: dict[str, Any], reward: Path) -> dict[str, str]:
        """What test.sh gets to grade the finished attempt."""

    def check_before_grading(self) -> None:
        """Refuse to grade evidence that is not this attempt's."""

    def _validate_definition(self):
        pass

    async def wait_ready(self) -> bool:
        """False when the attempt ended before its world was ready."""
        assert self.attempt is not None
        ready = asyncio.create_task(self.ready.wait())
        try:
            done, _ = await asyncio.wait(
                (ready, self.attempt), return_when=asyncio.FIRST_COMPLETED
            )
            return self.attempt not in done
        finally:
            ready.cancel()
            await asyncio.gather(ready, return_exceptions=True)

    async def wait_released(self) -> None:
        """Wait until Harbor's agent has ended, even if the attempt is cancelled.

        The attempt's own deadline cannot stop Harbor's separate agent task, so its
        world must stay up until Harbor releases it (verification or teardown).
        """
        try:
            await self.release.wait()
        finally:
            released = asyncio.create_task(self.release.wait())
            while not released.done():
                try:
                    await asyncio.shield(released)
                except asyncio.CancelledError:
                    pass

    def _task_script(self, source_dir: str, relative: str) -> bytes:
        """The task's own script, if the uploaded copy matches it byte for byte."""
        expected = (self.environment_dir.parent / relative).read_bytes()
        name = Path(relative).name
        if (Path(source_dir) / name).read_bytes() != expected:
            raise ValueError(f"{name} does not match the task's {relative}")
        return expected

    async def _run_script(
        self,
        source: bytes,
        work: Path,
        env: dict[str, str],
        log: Path,
        timeout_sec: int | None,
    ) -> int:
        """Run a verified task script with /bin/sh; return its exit code (124 on timeout)."""
        work = work.resolve()  # the script runs with cwd=work
        work.mkdir(parents=True, exist_ok=True)
        script = work / "script.sh"
        script.write_bytes(source)
        process = await asyncio.create_subprocess_exec(
            "/bin/sh",
            str(script),
            cwd=work,
            env={"PATH": "/usr/bin:/bin", **env},
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            start_new_session=True,
        )
        output = b""
        try:
            async with asyncio.timeout(
                min(timeout_sec or SCRIPT_TIMEOUT, SCRIPT_TIMEOUT)
            ):
                output, _ = await process.communicate()
            code = process.returncode
            assert code is not None
        except TimeoutError:
            code = 124
        finally:
            if process.returncode is None:
                os.killpg(process.pid, signal.SIGKILL)
                await process.wait()
            log.write_bytes(output)
        return code

    @property
    def verifier_out(self) -> Path:
        """Where test.sh writes; download_dir hands it to Harbor."""
        return self.trial_paths.trial_dir / "host-verifier"

    async def stop(self, delete: bool) -> None:
        if self.attempt is not None:
            self.release.set()
            if not self.attempt.done() and not self.ready.is_set():
                self.attempt.cancel()
            cancelled = False
            while not self.attempt.done():
                try:
                    await asyncio.shield(self.attempt)
                except asyncio.CancelledError:
                    cancelled = True
            if not self.attempt.cancelled():
                self.attempt.result()
            task = asyncio.current_task()
            if cancelled and task is not None and task.cancelling():
                raise asyncio.CancelledError

    async def upload_file(self, source_path, target_path) -> None:
        raise ValueError("unsupported upload")

    async def upload_dir(self, source_dir, target_dir):
        if target_dir == "/solution":
            self.solution = self._task_script(source_dir, "solution/solve.sh")
        elif target_dir == "/tests":
            self.verifier = self._task_script(source_dir, "tests/test.sh")
        else:
            raise ValueError("unsupported upload")

    async def download_file(self, source_path, target_path):
        if source_path != ORACLE_LOG:
            raise ValueError("unsupported download")
        log = self.trial_paths.agent_dir / "oracle.txt"
        if Path(target_path).resolve() != log.resolve():
            shutil.copyfile(log, target_path)

    async def download_dir(self, source_dir, target_dir):
        target = Path(target_dir)
        target.mkdir(parents=True, exist_ok=True)
        if source_dir == "/logs/agent":
            return  # Host-side agents have already written their own logs.
        if source_dir == "/logs/verifier":
            for name in ("reward.txt", "test-stdout.txt"):
                if (self.verifier_out / name).is_file():
                    shutil.copyfile(self.verifier_out / name, target / name)
            return
        raise ValueError("unsupported download")

    async def exec(
        self,
        command: str,
        cwd: str | None = None,
        env: dict[str, str] | None = None,
        timeout_sec: int | None = None,
        user: str | int | None = None,
    ) -> ExecResult:
        code = 0
        if command == REWARD_CLEAR:
            (self.verifier_out / "reward.txt").unlink(missing_ok=True)
        elif (command == TEST_CHMOD and self.verifier is not None) or (
            command == ORACLE_CHMOD and self.solution is not None
        ):
            pass
        elif command == ORACLE_RUN and self.solution is not None:
            code = await self.run_solution(timeout_sec)
        elif command == TEST_RUN and self.verifier is not None:
            if self.attempt is None:
                raise RuntimeError("environment not started")
            self.check_before_grading()
            self.release.set()
            # Writers stopped, final state saved and cleanup done before grading.
            result = await asyncio.shield(self.attempt)
            self.verifier_out.mkdir(parents=True, exist_ok=True)
            code = await self._run_script(
                self.verifier,
                self.verifier_out / "work",
                self.grading_env(result, (self.verifier_out / "reward.txt").resolve()),
                self.verifier_out / "test-stdout.txt",
                timeout_sec,
            )
        else:
            raise ValueError("unsupported environment command")
        return ExecResult(return_code=code, stdout="", stderr="")
