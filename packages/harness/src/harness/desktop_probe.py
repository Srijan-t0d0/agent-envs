"""Coordinate-frame calibration: one red circle per image, no desktop needed.

Uses the desktop attempt's own system prompt and computer_action tool, so the
reading chosen here applies to the same request the attempt will send.
"""

import argparse
import asyncio
import json
import math
import os
import re
import statistics
import struct
import zlib
from pathlib import Path
from typing import Any

import httpx

from harness.browser_protocol import decision, decision_snapshot, strict_object
from harness.desktop import HEIGHT, WIDTH
from harness.desktop_agent import SYSTEM, TOOLS, to_pixels
from harness.evidence import observation_message, sanitize, save
from harness.loop import Message, Provider
from harness.openrouter import OpenRouterProvider

TARGETS = [(1000, 150), (200, 600)]
REPEATS = 3
RADIUS = 18
PROMPT = "Click the centre of the red circle."
READINGS = ("pixels", "relative_1000", "swapped")


def target_png(cx: int, cy: int, radius: int = RADIUS) -> bytes:
    """A 1280x720 RGB PNG: light background, one filled red circle."""
    background, red = b"\xf4\xf4\xf4", b"\xdc\x14\x14"
    rows = []
    for y in range(HEIGHT):
        row = bytearray(b"\0")  # filter type: none
        for x in range(WIDTH):
            row += red if (x - cx) ** 2 + (y - cy) ** 2 <= radius**2 else background
        rows.append(bytes(row))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + kind
            + data
            + struct.pack(">I", zlib.crc32(kind + data))
        )

    header = struct.pack(">IIBBBBB", WIDTH, HEIGHT, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(b"".join(rows), 9))
        + chunk(b"IEND", b"")
    )


def readings(x: int, y: int) -> dict[str, tuple[int, int]]:
    return {
        "pixels": to_pixels("pixels", x, y),
        "relative_1000": to_pixels("relative_1000", x, y),
        "swapped": (y, x),
    }


def answer_coordinates(reply: Message) -> tuple[int, int] | None:
    """Raw x,y from exactly one computer_action click; anything else is no answer."""
    try:
        _, calls = decision(reply)
        if len(calls) != 1 or calls[0]["function"]["name"] != "computer_action":
            return None
        value = strict_object(calls[0]["function"]["arguments"])
    except (ValueError, TypeError, KeyError):
        return None
    x, y = value.get("x"), value.get("y")
    if type(x) is not int or type(y) is not int:
        return None
    return x, y


def summarize(answers: list[Message]) -> Message:
    """Per reading: distances to target; best reading has the lowest median."""
    valid = [a for a in answers if a["raw"] is not None]
    result: Message = {
        "answers": len(answers),
        "valid_answers": len(valid),
        "readings": {},
        "best_reading": None,
    }
    if not valid:
        return result
    for name in READINGS:
        errors = [a["errors_px"][name] for a in valid]
        result["readings"][name] = {
            "median_px": statistics.median(errors),
            "worst_px": max(errors),
        }
    best = min(READINGS, key=lambda n: result["readings"][n]["median_px"])
    result["best_reading"] = best
    result["best_median_px"] = result["readings"][best]["median_px"]
    result["best_worst_px"] = result["readings"][best]["worst_px"]
    return result


async def probe(provider: Provider, out: Path, *, call_timeout: float = 60) -> Message:
    out.mkdir(parents=True, exist_ok=False)
    targets: list[Message] = []
    for index, (cx, cy) in enumerate(TARGETS, 1):
        ident = f"obs-{index:04d}"
        (out / f"{ident}.png").write_bytes(target_png(cx, cy))
        targets.append({"observation_id": ident, "centre": [cx, cy], "radius": RADIUS})
    answers: list[Message] = []
    calls_start = len(getattr(provider, "calls", []))
    for target in targets:
        cx, cy = target["centre"]
        for repeat in range(1, REPEATS + 1):
            messages: list[Message] = [
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": PROMPT},
                observation_message(out, target["observation_id"]),
            ]
            row: Message = {
                "observation_id": target["observation_id"],
                "target": [cx, cy],
                "repeat": repeat,
                "raw": None,
                "errors_px": None,
                "reply": None,
                "error": None,
            }
            try:
                async with asyncio.timeout(call_timeout):
                    reply = await provider.complete(messages, TOOLS)
                row["reply"] = decision_snapshot(reply)
                raw = answer_coordinates(reply)
            except Exception as error:  # noqa: BLE001 - record and continue
                # Provider messages are sanitized on write; keep them for diagnosis.
                row["error"] = f"{type(error).__name__}: {str(error)[:300]}"
                raw = None
            calls = getattr(provider, "calls", [])[calls_start:]
            row["usage"] = calls[-1].get("usage") if calls and row["reply"] else None
            if raw is not None:
                row["raw"] = list(raw)
                row["errors_px"] = {
                    name: round(math.dist(point, (cx, cy)), 1)
                    for name, point in readings(*raw).items()
                }
            answers.append(row)
            with (out / "responses.jsonl").open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(sanitize(row), ensure_ascii=False) + "\n")
    usage: list[Message] = [a["usage"] for a in answers if isinstance(a["usage"], dict)]
    costs = [
        float(c)
        for u in usage
        if isinstance(c := u.get("cost"), (int, float)) and not isinstance(c, bool)
    ]
    summary = {
        "model": getattr(provider, "model", None),
        "provider_class": type(provider).__name__,
        "system_prompt": SYSTEM,
        "tool_schema": TOOLS,
        "prompt": PROMPT,
        "display": {"width": WIDTH, "height": HEIGHT},
        "targets": targets,
        "calls": len(answers),
        **summarize(answers),
        "prompt_tokens": sum(int(u.get("prompt_tokens") or 0) for u in usage) or None,
        "completion_tokens": sum(int(u.get("completion_tokens") or 0) for u in usage)
        or None,
        # A total only when every call reported a cost.
        "cost_usd": sum(costs) if costs and len(costs) == len(answers) else None,
    }
    save(out / "probe.json", sanitize(summary))
    return summary


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(prog="python -m harness.desktop_probe")
    result.add_argument("--model", action="append", required=True)
    result.add_argument("--out", type=Path, default=Path("runs/desktop-probe"))
    result.add_argument(
        "--cost-approved",
        action="store_true",
        required=True,
        help=f"confirm user approval of {len(TARGETS) * REPEATS} paid calls per model",
    )
    return result


async def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    key = os.environ.get("OPENROUTER_API_KEY")
    if not key:
        raise SystemExit("OPENROUTER_API_KEY is not set")
    results: dict[str, Any] = {}
    async with httpx.AsyncClient(
        base_url="https://openrouter.ai/api/v1",
        headers={"Authorization": f"Bearer {key}"},
        timeout=60,
    ) as http:
        for model in args.model:
            provider = OpenRouterProvider(http, model)
            out = args.out / re.sub(r"[^A-Za-z0-9._-]", "__", model)
            summary = await probe(provider, out)
            results[model] = {
                k: summary[k]
                for k in (
                    "valid_answers",
                    "best_reading",
                    "readings",
                    "prompt_tokens",
                    "completion_tokens",
                    "cost_usd",
                )
                if k in summary
            }
    print(json.dumps(results, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
