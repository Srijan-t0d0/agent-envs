"""Explicit opt-in local fixture commands; never invokes a model provider."""

import argparse
import asyncio
import json
import sys
from pathlib import Path

from harness.desktop_check import NOTE, acceptance, isolation, resource_audit, scripted
from harness.desktop_faults import failure_checks
from harness.desktop_runtime import Desktop, recover
from harness.evidence import save


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description=__doc__)
    sub = result.add_subparsers(dest="command", required=True)
    for name in ("start", "scripted", "check"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--image", required=True)
        cmd.add_argument("--firewall-image", required=True)
        cmd.add_argument("--artifacts", type=Path, required=True)
        cmd.add_argument(
            "--desktop-approved",
            action="store_true",
            required=True,
            help="Approve local containers and the trusted firewall sidecar's NET_ADMIN/NET_RAW",
        )
    for name in ("observe", "recover"):
        cmd = sub.add_parser(name)
        cmd.add_argument("attempt", type=Path)
    return result


async def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    if args.command == "recover":
        result = await recover(args.attempt)
        print(json.dumps(result, indent=2))
        return 0 if result["removal_verified"] else 1
    if args.command == "observe":
        receipt = json.loads((args.attempt / "attempt.json").read_text())
        print(
            json.dumps(
                {
                    "url": receipt.get("observer_url"),
                    "password_file": str(args.attempt / ".observer-password"),
                    "view_only": True,
                    "note": "Enter password locally; never put it in a URL or evidence log.",
                },
                indent=2,
            )
        )
        return 0
    if args.command == "check":
        args.artifacts.mkdir(parents=True, exist_ok=False)
        result = {}
        try:
            result["acceptance"] = await acceptance(
                args.artifacts / "acceptance", args.image, args.firewall_image
            )
            result["failures"] = await failure_checks(
                args.artifacts / "failures", args.image, args.firewall_image
            )
        finally:
            result["audit"] = await resource_audit(args.artifacts)
            result["pass"] = bool(
                result.get("acceptance", {}).get("pass")
                and result.get("failures", {}).get("pass")
                and result["audit"]["no_owned_resources"]
            )
            save(args.artifacts / "check.json", result)
        print(json.dumps(result, indent=2))
        return 0 if result["pass"] else 1
    desktop = Desktop(args.artifacts, args.image, args.firewall_image)
    try:
        await desktop.start()
        print(
            json.dumps(
                {
                    "attempt": str(desktop.path),
                    "observer_url": desktop.receipt["observer_url"],
                }
            ),
            flush=True,
        )
        if args.command == "start":
            # Bounded manual observation only. Acceptance always uses view-only VNC too.
            async with asyncio.timeout(300):
                await asyncio.Event().wait()
        else:
            async with asyncio.timeout(120):
                await isolation(desktop)
                await scripted(desktop.executor.act)
                grade = await desktop.freeze_and_grade(NOTE.encode("utf-8"))
            print(json.dumps({"grade": grade, "attempt": str(desktop.path)}, indent=2))
            return 0 if grade and grade["pass"] else 1
    finally:
        if desktop.path.exists():
            original = sys.exception()
            try:
                await desktop.close()
            except Exception:  # Never replace the original driver error.
                if original is None:
                    raise
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(asyncio.run(main()))
    except KeyboardInterrupt:
        raise SystemExit(130) from None
