"""One task across Chatter and local files, on the XFCE desktop.

The Chatter world runs on the host as in any other attempt. The desktop's browser
reaches that one app through the firewall sidecar and nothing else. Files are
graded from the frozen desktop, Chatter from independent SQL snapshots; the attempt
passes only when both do.

Run: python -m chatter_rollout.desktop {scripted,model} --help
"""

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from chatter_rollout.attempt import run_attempt
from chatter_rollout.scenario import HANDOFF_TEXT, SCENARIOS
from harness.desktop_agent import FULL, Frame, run_desktop_agent
from harness.desktop_check import (
    FILE_THE_INVOICE,
    isolation,
    resource_audit,
    script_provider,
)
from harness.desktop_runtime import XFCE, Desktop
from harness.desktop_tasks import INVOICE
from harness.evidence import save
from harness.loop import Provider

SCENARIO = "invoice-handoff-v1"
# Read Dia's request in the browser, file the invoice, then post the total.
SCRIPT: list[dict[str, Any]] = [
    {"kind": "press", "key": "Alt+Tab"},
    {"kind": "wait", "ms": 1000},
    {"kind": "press", "key": "Alt+Tab"},
    {"kind": "wait", "ms": 500},
    *FILE_THE_INVOICE,
    {"kind": "press", "key": "Alt+Tab"},
    {"kind": "wait", "ms": 500},
    {"kind": "click", "x": 700, "y": 625},  # The #general composer
    {"kind": "type", "text": HANDOFF_TEXT},
    {"kind": "wait", "ms": 500},
    {"kind": "press", "key": "Enter"},
    {"kind": "wait", "ms": 1000},
]


async def handoff(
    root: Path,
    provider: Provider,
    *,
    image: str,
    firewall_image: str,
    postgres_image: str,
    frontend: Path,
    frame: Frame = "pixels",
    action_limit: int = 50,
    timeout: float = 210,
    provider_timeout: float = 60,
) -> dict[str, Any]:
    result: dict[str, Any] = {"files": None, "isolation": False}

    async def agent(url: str, artifacts: Path) -> None:
        port = urlsplit(url).port
        assert port is not None
        artifacts.mkdir(parents=True, exist_ok=True)
        desktop = Desktop(
            artifacts,
            image,
            firewall_image,
            profile=XFCE,
            files=INVOICE.start,
            app_port=port,
        )
        summary: dict[str, Any] = {"stop_reason": "error", "error": None}
        try:
            await desktop.start(timeout=60)
            await isolation(desktop)
            result["isolation"] = True
            summary = await run_desktop_agent(
                provider,
                SCENARIOS[SCENARIO].instruction,
                desktop,
                INVOICE.expected,
                frame=frame,
                surface=FULL,
                action_limit=action_limit,
                timeout=timeout,
                provider_timeout=provider_timeout,
            )
            result["files"] = summary["grade"]
        except Exception as error:  # noqa: BLE001 - reported through the summary
            summary["error"] = {"phase": "desktop", "type": type(error).__name__}
        finally:
            # run_attempt trusts Chatter's final state only once no browser can write.
            cleanup_errors = []
            if desktop.path.exists() and desktop.receipt.get("state") != "removed":
                try:
                    await desktop.close()
                except Exception as error:  # noqa: BLE001
                    cleanup_errors.append(
                        {"resource": desktop.ident, "type": type(error).__name__}
                    )
            save(
                artifacts / "summary.json",
                {**summary, "cleanup_errors": cleanup_errors},
            )

    receipt = await run_attempt(
        root,
        postgres_image=postgres_image,
        frontend=frontend,
        mode="desktop",
        scenario=SCENARIO,
        execution_timeout=300,
        external_agent=agent,
    )
    files = result["files"] or {}
    result.update(
        {
            "attempt": receipt["artifacts"],
            "primary": receipt["primary"],
            "chatter": receipt["grade"],
            "cleanup": receipt["cleanup"]["status"],
            "cost_usd": receipt["cost_usd"],
            "pass": files.get("pass") is True
            and receipt["grade"] is True
            and receipt["cleanup"]["status"] == "complete",
        }
    )
    save(Path(receipt["artifacts"]) / "handoff.json", result)
    return result


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description=__doc__)
    sub = result.add_subparsers(dest="command", required=True)
    for name in ("scripted", "model"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--image", required=True, help="XFCE desktop image ID")
        cmd.add_argument("--firewall-image", required=True)
        cmd.add_argument("--postgres-image", required=True)
        cmd.add_argument("--frontend", type=Path, required=True)
        cmd.add_argument("--artifacts", type=Path, required=True)
        cmd.add_argument(
            "--desktop-approved",
            action="store_true",
            required=True,
            help="Approve local containers and the trusted firewall sidecar's NET_ADMIN/NET_RAW",
        )
    model = sub.choices["model"]
    model.add_argument("--model", required=True, help="image+tool capable model id")
    model.add_argument("--frame", choices=("pixels", "relative_1000"), required=True)
    model.add_argument(
        "--cost-approved",
        action="store_true",
        required=True,
        help="confirm the user approved this model, frame and estimated cost",
    )
    return result


async def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    shared = {
        "image": args.image,
        "firewall_image": args.firewall_image,
        "postgres_image": args.postgres_image,
        "frontend": args.frontend,
    }
    if args.command == "scripted":
        result = await handoff(args.artifacts, script_provider(SCRIPT), **shared)
    else:
        import httpx

        from harness.openrouter import OpenRouterProvider

        key = os.environ.get("OPENROUTER_API_KEY")
        if key is None or key == "":
            raise SystemExit("OPENROUTER_API_KEY is not set")
        async with httpx.AsyncClient(
            base_url="https://openrouter.ai/api/v1",
            headers={"Authorization": f"Bearer {key}"},
            timeout=60,
        ) as http:
            result = await handoff(
                args.artifacts,
                OpenRouterProvider(http, args.model),
                frame=args.frame,
                **shared,
            )
    audit = await resource_audit(args.artifacts)
    print(json.dumps({**result, "audit": audit}, indent=2))
    return 0 if result["pass"] and audit["no_owned_resources"] else 1


if __name__ == "__main__":
    try:
        sys.exit(asyncio.run(main()))
    except KeyboardInterrupt:
        sys.exit(130)
