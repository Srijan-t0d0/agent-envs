"""Opt-in live fault checks; every cleanup is scoped to an ownership receipt."""

import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any, override

from harness.desktop import DesktopCommandError, command
from harness.desktop_runtime import Desktop, recover
from harness.desktop_tasks import NOTE
from harness.evidence import save

MARKER = "/tmp/fault-inflight-dispatched"
# Writes a dispatch marker, then holds the real paste long past every deadline.
INFLIGHT = (
    f"printf dispatched > {MARKER} && sleep 30 && "
    "exec /usr/bin/python3 /opt/desktop/guest.py type"
)
ALIVE = (
    "import os,pathlib\n"
    "me=str(os.getpid())\n"
    "def cmd(p):\n"
    " try: return p.read_bytes()\n"
    " except OSError: return b''\n"
    "print(any(b'fault-inflight' in cmd(p) for p in pathlib.Path('/proc')"
    ".glob('[0-9]*/cmdline') if p.parent.name!=me))"
)


class FailsAfterFirewall(Desktop):
    """Stops once the network and firewall exist, so that cleanup has work to do."""

    @override
    async def _start_guest(self, fw: str) -> str:
        raise RuntimeError("Injected startup failure")


async def _dispatch_marker(desktop: Desktop, action: asyncio.Task[None]) -> None:
    async with asyncio.timeout(10):
        while True:
            try:
                await command(
                    "exec", desktop.name("desktop"), "test", "-f", MARKER, timeout=2
                )
                return
            except DesktopCommandError:
                if action.done():
                    raise RuntimeError("input ended before dispatch marker") from None
                await asyncio.sleep(0.05)


async def _inflight_alive(desktop: Desktop) -> bool:
    output = await command(
        "exec", desktop.name("desktop"), "/usr/bin/python3", "-c", ALIVE, timeout=5
    )
    return output.strip() == b"True"


async def _case(
    root: Path, image: str, firewall_image: str, case: str
) -> dict[str, Any]:
    runtime = FailsAfterFirewall if case == "startup" else Desktop
    desktop = runtime(root, image, firewall_image)
    result: dict[str, Any] = {
        "attempt_id": desktop.ident,
        "input": None,
        "final_evidence": None,
        "writers_stopped": False,
        "grading_possible": False,
        "grade": None,
        "cleanup": None,
    }
    started = False
    try:
        if case == "startup":
            try:
                await desktop.start()
            except RuntimeError as error:
                if str(error) != "Injected startup failure":
                    raise
                result["input"] = "not_dispatched"
                assert desktop.receipt["resources"]["network"]["id"]
                assert desktop.receipt["resources"]["firewall"]["id"]
            else:
                raise AssertionError("startup fault did not trigger")
        else:
            executor = await desktop.start()
            started = True
            if case == "invalid":
                try:
                    await executor.act({"kind": "click", "x": -1, "y": 0})
                except ValueError:
                    result["input"] = "rejected"
                else:
                    raise AssertionError("invalid action was accepted")
            else:
                executor.timeout = 2
                guest = executor.guest
                entered = asyncio.Event()
                dispatches = 0
                inflight = case.startswith("inflight")

                async def delayed(*args: str, data: bytes | None = None) -> bytes:
                    # Guest finished; only the host acknowledgement is withheld.
                    nonlocal dispatches
                    response = await guest(*args, data=data)
                    if args[-1] == "type":
                        dispatches += 1
                        entered.set()
                        await asyncio.Event().wait()
                    return response

                async def running(*args: str, data: bytes | None = None) -> bytes:
                    # Guest still running: marker first, real paste only after 30 s.
                    nonlocal dispatches
                    if args[-1] != "type":
                        return await guest(*args, data=data)
                    dispatches += 1
                    return await guest("/bin/sh", "-c", INFLIGHT, data=data)

                # Trusted fault injection.
                fault = running if inflight else delayed
                executor.guest = fault  # type: ignore[method-assign]  # ty: ignore[invalid-assignment]
                action = asyncio.create_task(
                    executor.act({"kind": "type", "text": "uncertain input"})
                )
                try:
                    if inflight:
                        await _dispatch_marker(desktop, action)
                        entered.set()
                    elif case == "cancel":
                        await asyncio.wait_for(entered.wait(), 10)
                except BaseException:
                    action.cancel()
                    await asyncio.gather(action, return_exceptions=True)
                    raise
                if case in ("cancel", "inflight_cancel"):
                    action.cancel()
                try:
                    await action
                except (TimeoutError, asyncio.CancelledError) as error:
                    expected = (
                        TimeoutError
                        if case.endswith("timeout")
                        else asyncio.CancelledError
                    )
                    if not isinstance(error, expected):
                        raise
                    result["input"] = "unknown"
                else:
                    raise AssertionError("input fault did not trigger")
                assert entered.is_set() and dispatches == 1 and executor.stopped
                if inflight:
                    # The interrupted guest operation must still be running when
                    # the lifecycle freezes the desktop.
                    alive = await _inflight_alive(desktop)
                    result["guest_operation_alive_before_freeze"] = alive
                    assert alive
                try:
                    await executor.act({"kind": "type", "text": "uncertain input"})
                except RuntimeError:
                    result["replay_rejected"] = True
                else:
                    raise AssertionError("stopped executor accepted replay")
                assert dispatches == 1
                rows = [
                    json.loads(line)
                    for line in (desktop.path / "trajectory.jsonl")
                    .read_text()
                    .splitlines()
                ]
                assert any(
                    row.get("event") == "observation"
                    and row.get("role") == "after_input_failure"
                    for row in rows
                )
                assert any(
                    row.get("event") == "action"
                    and row.get("execution", {}).get("status") == "unknown"
                    for row in rows
                )
                result["final_evidence"] = True
    finally:
        original = sys.exception()
        secondary: BaseException | None = None
        if started:
            try:
                await desktop.freeze_and_grade(NOTE.encode())
            except BaseException as error:  # noqa: BLE001 - retain the original failure
                secondary = error
                result["grading_error"] = type(error).__name__
            result.update(
                {
                    key: desktop.receipt.get(key)
                    for key in ("writers_stopped", "grading_possible", "grade")
                }
            )
            result["final_state_captured"] = desktop.receipt.get("final_state_captured")
            for key in ("pre_freeze_observation_id", "pre_freeze_evidence_error"):
                result[key] = desktop.receipt.get(key)
        try:
            if desktop.path.exists():
                await desktop.close()
        except BaseException as error:  # noqa: BLE001 - retain the original failure
            secondary = secondary or error
            result["cleanup_error"] = type(error).__name__
        result["cleanup"] = desktop.receipt.get("cleanup")
        try:
            save(root / f"{case}.json", result)
        except BaseException as error:  # noqa: BLE001 - retain the original failure
            secondary = secondary or error
        if original is None and secondary is not None:
            raise secondary
    assert result["cleanup"] and result["cleanup"]["removal_verified"]
    if started:
        assert result["writers_stopped"]
        if case.startswith("inflight"):
            # The paste never ran: freezing stopped the still-running utility.
            assert result["grade"] and result["grade"].get("reason") == "file_missing"
        if case == "invalid":
            assert result["grade"] and result["grade"].get("reason") == "file_missing"
    return result


async def _hold(root: Path, image: str, firewall_image: str) -> None:
    desktop = Desktop(root, image, firewall_image)
    executor = await desktop.start()
    await executor.act({"kind": "type", "text": "hard kill input"})
    save(
        root / "driver-ready.json",
        {"path": str(desktop.path.resolve()), "attempt_id": desktop.ident},
    )
    # Deliberately no finally: the parent kills this driver to exercise receipt recovery.
    await asyncio.Event().wait()


async def _hardkill(root: Path, image: str, firewall_image: str) -> dict[str, Any]:
    directory = root / "hardkill-driver"
    directory.mkdir()
    env = {
        key: os.environ[key] for key in ("PATH", "HOME", "LANG") if key in os.environ
    }
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1])
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "harness.desktop_faults",
        "--hold",
        str(directory),
        image,
        firewall_image,
        env=env,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )
    result: dict[str, Any] = {
        "input": "not_confirmed",
        "final_evidence": None,
        "writers_stopped": None,
        "grading_possible": False,
        "grade": None,
        "cleanup": None,
    }
    try:
        async with asyncio.timeout(60):
            while not (directory / "driver-ready.json").exists():
                if process.returncode is not None:
                    raise RuntimeError("hold driver exited before ready")
                await asyncio.sleep(0.1)
        ready = json.loads((directory / "driver-ready.json").read_text())
        path = Path(ready["path"])
        assert path.parent == directory.resolve() and path.name == ready["attempt_id"]
        result.update(
            {"attempt_id": ready["attempt_id"], "input": "operation_returned"}
        )
    finally:
        if process.returncode is None:
            process.kill()
        await process.wait()
        result["returncode"] = process.returncode
        try:
            receipts = list(directory.glob("*/attempt.json"))
            cleanups = [await recover(receipt.parent) for receipt in receipts]
            result["cleanup"] = cleanups
        finally:
            save(root / "hardkill.json", result)
    assert len(cleanups) == 1 and cleanups[0]["removal_verified"]
    assert process.returncode == -9
    return result


async def failure_checks(root: Path, image: str, firewall_image: str) -> dict[str, Any]:
    root.mkdir(parents=True, exist_ok=False)
    results: dict[str, Any] = {}
    try:
        for case in (
            "invalid",
            "startup",
            "timeout",
            "cancel",
            "inflight_timeout",
            "inflight_cancel",
        ):
            results[case] = await _case(root, image, firewall_image, case)
        results["hardkill"] = await _hardkill(root, image, firewall_image)
        results["pass"] = True
        return results
    finally:
        save(root / "failure-matrix.json", results)


if __name__ == "__main__":
    if len(sys.argv) != 5 or sys.argv[1] != "--hold":
        raise SystemExit(
            "usage: python -m harness.desktop_faults --hold ROOT IMAGE FIREWALL_IMAGE"
        )
    asyncio.run(_hold(Path(sys.argv[2]), sys.argv[3], sys.argv[4]))
