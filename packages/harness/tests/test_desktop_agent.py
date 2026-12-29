"""Offline desktop model loop: real Executor dispatch, fake guest and runtime."""

import asyncio
import base64
import itertools
import json
from pathlib import Path
from typing import Any

import pytest
from test_desktop import png

from harness import (
    desktop,
    desktop_agent,
    desktop_files,
    desktop_probe,
    evidence,
    visual,
)
from harness.desktop_tasks import INSTRUCTION, NOTE
from harness.provider import Message, ScriptedProvider


def action(arguments: dict[str, Any] | str, ident: str = "call") -> Message:
    return {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {
                "id": ident,
                "type": "function",
                "function": {
                    "name": "computer_action",
                    "arguments": arguments
                    if isinstance(arguments, str)
                    else json.dumps(arguments),
                },
            }
        ],
    }


class FakeDesktop:
    """The runtime surface the loop uses; guest commands are recorded, not run."""

    def __init__(self, path: Path, *, verified: bool = True, hang: bool = False):
        path.mkdir()
        self.path = path
        self.verified = verified
        self.receipt: dict[str, Any] = {"attempt_id": "a" * 32, "state": "ready"}
        self.executor = desktop.Executor("guest", "a" * 32, path)
        self.guest_calls: list[tuple[str, ...]] = []
        self.events: list[str] = []
        self.hang = hang

        async def guest(*args: str, data: bytes | None = None) -> bytes:
            self.guest_calls.append(args)
            if args[-1] == "screenshot":
                return png()
            if self.hang and args[0] == "xdotool":
                await asyncio.Event().wait()
            return b""

        self.executor.guest = guest  # type: ignore[method-assign]

    def verified_executor(self) -> desktop.Executor:
        if not self.verified:
            raise RuntimeError("Desktop is not ready and isolation-verified")
        return self.executor

    async def freeze_and_grade(
        self, expected: bytes | desktop_files.Tree
    ) -> dict[str, Any]:
        self.events.append("freeze_and_grade")
        self.executor.stopped = True
        self.receipt["writers_stopped"] = True
        return {"pass": expected == NOTE.encode(), "source": "fake"}

    async def close(self) -> None:
        self.events.append("close")
        self.receipt["state"] = "removed"
        self.receipt["cleanup"] = {"removal_verified": True}

    def dispatched(self) -> list[tuple[str, ...]]:
        return [c for c in self.guest_calls if c[-1] not in ("screenshot", "release")]

    def rows(self, event: str) -> list[Message]:
        lines = (self.path / "trajectory.jsonl").read_text().splitlines()
        return [r for r in map(json.loads, lines) if r["event"] == event]


def run(
    provider: Any, fake: FakeDesktop, frame: desktop_agent.Frame = "pixels", **kw: Any
) -> Message:
    return asyncio.run(
        desktop_agent.run_desktop_agent(
            provider, INSTRUCTION, fake, NOTE.encode(), frame=frame, **kw
        )
    )


SCRIPT: list[dict[str, Any]] = [
    {"kind": "click", "x": 200, "y": 180},
    {"kind": "type", "text": NOTE},
    {"kind": "press", "key": "Control+S"},
    {"kind": "type", "text": "/workspace/note.txt"},
    {"kind": "click", "x": 1047, "y": 692},
    {"kind": "done"},
]


def test_scripted_save_runs_grade_and_close(tmp_path: Path) -> None:
    fake = FakeDesktop(tmp_path / "attempt")
    provider = ScriptedProvider([action(a, f"c{i}") for i, a in enumerate(SCRIPT)])
    summary = run(provider, fake)
    assert summary["stop_reason"] == "done"
    assert summary["decisions"] == 6 and summary["rejected_actions"] == 0
    assert summary["grade"] == {"pass": True, "source": "fake"}
    assert fake.events == ["freeze_and_grade", "close"]
    assert summary["cleanup_status"] == "removed"
    assert summary["agent_mode"] == "desktop"
    assert summary["coordinate_frame"] == "pixels"
    assert summary["provider_class"] == "ScriptedProvider"
    # No usage reported by the provider: totals stay unknown, never invented.
    assert summary["usage"] is None and summary["cost_usd"] is None
    assert fake.dispatched()[0] == (
        "xdotool",
        "mousemove",
        "200",
        "180",
        "click",
        "1",
    )
    assert ("xdotool", "key", "--clearmodifiers", "ctrl+s") in fake.dispatched()
    decisions = fake.rows("agent_decision")
    assert [d["execution"]["status"] for d in decisions] == [
        "operation_returned"
    ] * 5 + ["done_declared"]
    assert decisions[0]["raw_coordinates"] == {"x": 200, "y": 180}
    assert decisions[0]["pixel_coordinates"] == {"x": 200, "y": 180}
    for before, after in itertools.pairwise(decisions):
        assert before["next_observation_id"] == after["observation_id"]
    saved = json.loads((fake.path / "summary.json").read_text())
    assert saved["stop_reason"] == "done" and saved["grade"]["pass"]
    assert "data:image/" not in (fake.path / "trajectory.jsonl").read_text()


def test_unverified_desktop_makes_no_provider_call(tmp_path: Path) -> None:
    fake = FakeDesktop(tmp_path / "attempt", verified=False)
    provider = ScriptedProvider([action({"kind": "done"})])
    summary = run(provider, fake)
    assert provider.seen == []
    assert summary["stop_reason"] == "not_verified"
    assert summary["grade"] is None
    assert fake.events == ["close"]
    assert fake.guest_calls == []


@pytest.mark.parametrize(
    "arguments",
    [
        {"kind": "click", "x": 1280, "y": 10},
        {"kind": "click", "x": 10, "y": -1},
        {"kind": "click", "x": 1.5, "y": 10},
        {"kind": "click", "x": True, "y": 10},
        {"kind": "press", "key": "Control+Q"},
        {"kind": "type", "text": "x", "extra": 1},
        {"kind": "done", "x": 1},
        "not json",
    ],
)
def test_invalid_action_is_rejected_without_dispatch(
    tmp_path: Path, arguments: Any
) -> None:
    fake = FakeDesktop(tmp_path / "attempt")
    provider = ScriptedProvider([action(arguments), action({"kind": "done"}, "d")])
    summary = run(provider, fake)
    assert summary["stop_reason"] == "done"
    assert summary["rejected_actions"] == 1
    assert fake.dispatched() == []
    first = fake.rows("agent_decision")[0]
    assert first["execution"]["status"] == "rejected"
    # The rejection reached the model as the tool result before its next decision.
    second_input = provider.seen[1]
    assert second_input[-2]["role"] == "tool"
    assert second_input[-2]["content"].startswith("rejected:")
    assert second_input[-1]["content"][1]["type"] == "image_url"


def test_text_only_reply_is_rejected_and_explained(tmp_path: Path) -> None:
    fake = FakeDesktop(tmp_path / "attempt")
    provider = ScriptedProvider(
        [{"role": "assistant", "content": "thinking"}, action({"kind": "done"})]
    )
    summary = run(provider, fake)
    assert summary["rejected_actions"] == 1
    assert provider.seen[1][-2] == {
        "role": "user",
        "content": "rejected: exactly one computer_action is required",
    }


def test_action_limit_freezes_grades_and_closes(tmp_path: Path) -> None:
    fake = FakeDesktop(tmp_path / "attempt")
    provider = ScriptedProvider([action({"kind": "wait", "ms": 0})] * 3)
    summary = run(provider, fake, action_limit=3)
    assert summary["stop_reason"] == "action_limit"
    assert summary["infrastructure_failure"] is False
    assert summary["decisions"] == 3
    assert fake.events == ["freeze_and_grade", "close"]


class SlowProvider(ScriptedProvider):
    async def complete(self, messages: list[Message], tools: list[Message]) -> Message:
        await asyncio.Event().wait()
        raise AssertionError


class FailingProvider(ScriptedProvider):
    async def complete(self, messages: list[Message], tools: list[Message]) -> Message:
        raise RuntimeError("provider down")


def test_deadline_freezes_grades_and_closes(tmp_path: Path) -> None:
    fake = FakeDesktop(tmp_path / "attempt")
    summary = run(SlowProvider([]), fake, timeout=0.2, provider_timeout=10)
    assert summary["stop_reason"] == "deadline"
    assert summary["infrastructure_failure"] is True
    assert fake.events == ["freeze_and_grade", "close"]
    assert fake.rows("agent_decision")[0]["terminal_error"]["phase"] == "provider"


def test_provider_error_freezes_grades_and_closes(tmp_path: Path) -> None:
    fake = FakeDesktop(tmp_path / "attempt")
    summary = run(FailingProvider([]), fake)
    assert summary["stop_reason"] == "provider_error"
    assert summary["infrastructure_failure"] is True
    assert summary["error"] == {"phase": "provider", "type": "RuntimeError"}
    assert fake.events == ["freeze_and_grade", "close"]


def test_cancellation_freezes_grades_closes_and_reraises(tmp_path: Path) -> None:
    fake = FakeDesktop(tmp_path / "attempt")

    async def main() -> None:
        task = asyncio.create_task(
            desktop_agent.run_desktop_agent(
                SlowProvider([]), INSTRUCTION, fake, NOTE.encode(), frame="pixels"
            )
        )
        await asyncio.sleep(0.1)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(main())
    assert fake.events == ["freeze_and_grade", "close"]
    saved = json.loads((fake.path / "summary.json").read_text())
    assert saved["stop_reason"] == "cancelled"
    assert saved["infrastructure_failure"] is None


def test_timed_out_input_is_not_repeated(tmp_path: Path) -> None:
    fake = FakeDesktop(tmp_path / "attempt", hang=True)
    fake.executor.timeout = 0.05
    click = action({"kind": "click", "x": 5, "y": 5})
    summary = run(ScriptedProvider([click, click]), fake)
    assert summary["stop_reason"] == "executor_error"
    assert len(fake.dispatched()) == 1
    assert fake.events == ["freeze_and_grade", "close"]


def test_usage_and_cost_recorded_only_when_supplied(tmp_path: Path) -> None:
    class Metered(ScriptedProvider):
        model = "vendor/model"

        def __init__(self, replies: list[Message]) -> None:
            super().__init__(replies)
            self.calls: list[dict[str, Any]] = []

        async def complete(
            self, messages: list[Message], tools: list[Message]
        ) -> Message:
            self.calls.append(
                {"provider": "X", "usage": {"prompt_tokens": 9, "cost": 0.5}}
            )
            return await super().complete(messages, tools)

    fake = FakeDesktop(tmp_path / "attempt")
    summary = run(
        Metered([action({"kind": "wait", "ms": 0}), action({"kind": "done"})]), fake
    )
    assert summary["model"] == "vendor/model"
    assert summary["cost_usd"] == 1.0
    assert fake.rows("agent_decision")[0]["provider_call"]["usage"]["cost"] == 0.5


# Coordinate frame


@pytest.mark.parametrize(
    ("frame", "raw", "pixels"),
    [
        ("pixels", (0, 0), (0, 0)),
        ("pixels", (1279, 719), (1279, 719)),
        ("relative_1000", (0, 0), (0, 0)),
        ("relative_1000", (500, 500), (640, 360)),
        ("relative_1000", (999, 999), (1279, 719)),
        ("relative_1000", (1000, 1000), (1280, 720)),
        ("relative_1000", (1, 1), (1, 1)),
        ("relative_1000", (781, 208), (1000, 150)),
    ],
)
def test_to_pixels(
    frame: desktop_agent.Frame, raw: tuple[int, int], pixels: tuple[int, int]
) -> None:
    assert desktop_agent.to_pixels(frame, *raw) == pixels


def test_relative_frame_has_no_rounding_ties() -> None:
    # Every 0-1000 value maps to a unique nearest pixel: no .5 ties to round.
    for v in range(1001):
        assert (v * 1280) % 1000 != 500 and (v * 720) % 1000 != 500


@pytest.mark.parametrize(
    ("frame", "raw", "ok"),
    [
        ("pixels", {"x": 1279, "y": 719}, True),
        ("pixels", {"x": 1280, "y": 0}, False),
        ("relative_1000", {"x": 999, "y": 999}, True),
        ("relative_1000", {"x": 1000, "y": 500}, False),
        ("relative_1000", {"x": 500, "y": 1000}, False),
        ("relative_1000", {"x": 1279, "y": 10}, False),
    ],
)
def test_range_check_applies_after_conversion(
    frame: desktop_agent.Frame, raw: dict[str, int], ok: bool
) -> None:
    call = action({"kind": "click", **raw})["tool_calls"][0]
    if ok:
        value, recorded = desktop_agent.parse_model_action(call, frame)
        assert recorded == raw
        assert (value["x"], value["y"]) == desktop_agent.to_pixels(
            frame, raw["x"], raw["y"]
        )
    else:
        with pytest.raises(desktop_agent.Rejected, match="converted to pixels"):
            desktop_agent.parse_model_action(call, frame)


def test_relative_frame_dispatches_converted_pixels_and_records_both(
    tmp_path: Path,
) -> None:
    fake = FakeDesktop(tmp_path / "attempt")
    provider = ScriptedProvider(
        [
            action({"kind": "click", "x": 500, "y": 250}),
            action({"kind": "scroll", "x": 999, "y": 999, "steps": -1}),
            action({"kind": "done"}),
        ]
    )
    summary = run(provider, fake, frame="relative_1000")
    assert summary["coordinate_frame"] == "relative_1000"
    assert fake.dispatched()[0] == (
        "xdotool",
        "mousemove",
        "640",
        "180",
        "click",
        "1",
    )
    assert fake.dispatched()[1][2:4] == ("1279", "719")
    first = fake.rows("agent_decision")[0]
    assert first["raw_coordinates"] == {"x": 500, "y": 250}
    assert first["pixel_coordinates"] == {"x": 640, "y": 180}
    assert first["model_frame"] == "relative_1000"
    # The executor's own action rows still carry pixels only.
    executed = [r for r in fake.rows("action")]
    assert executed[0]["parsed_action"] == {"kind": "click", "x": 640, "y": 180}
    assert executed[0]["coordinate_space"] == "desktop_pixels"


def test_executor_act_still_takes_pixels(tmp_path: Path) -> None:
    # Conversion lives only in the model loop; scripted drivers keep real pixels.
    fake = FakeDesktop(tmp_path / "attempt")
    asyncio.run(fake.executor.act({"kind": "click", "x": 1279, "y": 719}))
    assert fake.dispatched() == [("xdotool", "mousemove", "1279", "719", "click", "1")]
    with pytest.raises(ValueError):
        asyncio.run(fake.executor.act({"kind": "click", "x": 1280, "y": 0}))


# Request shape


def test_request_shape_matches_visual_runner(tmp_path: Path) -> None:
    fake = FakeDesktop(tmp_path / "attempt")
    provider = ScriptedProvider(
        [action({"kind": "wait", "ms": 0}), action({"kind": "done"})]
    )
    run(provider, fake)
    first = provider.seen[0]
    assert first[0] == {"role": "system", "content": desktop_agent.SYSTEM}
    assert first[1] == {"role": "user", "content": INSTRUCTION}
    # The same helper the visual runner uses builds the image message.
    assert first[2] == evidence.observation_message(fake.path, "obs-0001")
    image = first[2]["content"][1]
    assert set(image) == {"type", "image_url"} and set(image["image_url"]) == {"url"}
    assert image["image_url"]["url"].startswith("data:image/png;base64,")
    assert base64.b64decode(image["image_url"]["url"].split(",", 1)[1]) == png()
    # Tool list shape is the visual runner's: one object-root function tool.
    (tool,) = desktop_agent.TOOLS
    (reference,) = visual.TOOLS
    assert set(tool) == set(reference) and tool["type"] == "function"
    assert set(tool["function"]) == set(reference["function"])
    assert tool["function"]["name"] == "computer_action"
    assert tool["function"]["parameters"]["type"] == "object"
    second = provider.seen[1]
    assert [m["role"] for m in second] == [
        "system",
        "user",
        "user",
        "assistant",
        "tool",
        "user",
    ]
    assert second[-1] == evidence.observation_message(fake.path, "obs-0002")


def test_tool_schema_is_frame_neutral_and_desktop_only() -> None:
    params = desktop_agent.TOOLS[0]["function"]["parameters"]["properties"]
    assert params["x"] == params["y"] == {"type": "integer", "minimum": 0}
    assert params["kind"]["enum"] == [
        "click",
        "type",
        "press",
        "scroll",
        "wait",
        "done",
    ]
    assert params["key"]["enum"] == desktop_agent.BASIC_KEYS
    assert "steps" in params and "delta_y" not in params


# Calibration probe


def test_probe_png_has_circle_at_target(tmp_path: Path) -> None:
    from harness.png import png_bytes

    data = desktop_probe.target_png(1000, 150)
    png_bytes(base64.b64encode(data).decode())  # 1280x720, valid structure


def test_probe_readings_and_summary(tmp_path: Path) -> None:
    replies = [
        action({"kind": "click", "x": 781, "y": 208}),  # relative_1000 of (1000,150)
        action({"kind": "click", "x": 782, "y": 210}),
        {"role": "assistant", "content": "no tool"},
        action({"kind": "click", "x": 156, "y": 833}),  # relative_1000 of (200,600)
        action({"kind": "click", "x": 157, "y": 830}),
        action({"kind": "click", "x": 150, "y": 840}),
    ]
    provider = ScriptedProvider(replies)
    summary = asyncio.run(desktop_probe.probe(provider, tmp_path / "probe"))
    assert len(provider.seen) == 6
    assert provider.seen[0][0] == {"role": "system", "content": desktop_agent.SYSTEM}
    assert provider.seen[0][1]["content"] == desktop_probe.PROMPT
    assert summary["valid_answers"] == 5
    assert summary["best_reading"] == "relative_1000"
    assert summary["best_median_px"] < 3
    assert summary["readings"]["pixels"]["median_px"] > 100
    rows = (tmp_path / "probe" / "responses.jsonl").read_text().splitlines()
    assert len(rows) == 6
    assert json.loads(rows[2])["raw"] is None
    assert (tmp_path / "probe" / "obs-0002.png").exists()
    assert json.loads((tmp_path / "probe" / "probe.json").read_text())["calls"] == 6


def test_openbox_surface_refuses_xfce_actions() -> None:
    for value in (
        {"kind": "right_click", "x": 1, "y": 1},
        {"kind": "press", "key": "F2"},
    ):
        call = action(value)["tool_calls"][0]
        with pytest.raises(desktop_agent.Rejected):
            desktop_agent.parse_model_action(call, "pixels")
        parsed, _ = desktop_agent.parse_model_action(call, "pixels", desktop_agent.FULL)
        assert parsed == value


def test_drag_converts_both_ends() -> None:
    call = action({"kind": "drag", "x": 0, "y": 0, "to_x": 500, "to_y": 500})
    value, raw = desktop_agent.parse_model_action(
        call["tool_calls"][0], "relative_1000", desktop_agent.FULL
    )
    assert (value["to_x"], value["to_y"]) == (640, 360)
    assert raw == {"x": 0, "y": 0, "to_x": 500, "to_y": 500}


# Several actions in one reply


def batch(*actions: dict[str, Any]) -> Message:
    calls = [action(a, f"b{i}")["tool_calls"][0] for i, a in enumerate(actions)]
    return {"role": "assistant", "content": None, "tool_calls": calls}


CLICK = {"kind": "click", "x": 200, "y": 180}
TYPE = {"kind": "type", "text": "invoice"}
ENTER = {"kind": "press", "key": "Enter"}
DONE = {"kind": "done"}
XFCE = desktop_agent.FULL


def test_a_batch_runs_in_order_and_shows_only_the_last_screen(tmp_path: Path) -> None:
    fake = FakeDesktop(tmp_path / "attempt")
    provider = ScriptedProvider([batch(CLICK, TYPE, ENTER), action(DONE)])
    summary = run(provider, fake, surface=XFCE)
    assert (summary["decisions"], summary["actions"]) == (2, 4)
    assert [call[1] for call in fake.dispatched()] == [
        "mousemove",
        "/opt/desktop/guest.py",
        "key",
    ]
    assert [m["role"] for m in provider.seen[1][3:]] == ["assistant", *["tool"] * 3] + [
        "user"
    ]
    assert provider.seen[1][-1] == evidence.observation_message(fake.path, "obs-0004")
    first = fake.rows("agent_decision")[0]
    assert first["parsed_action"] == CLICK
    assert [row["parsed_action"] for row in first["actions"]] == [CLICK, TYPE, ENTER]
    assert [row["next_observation_id"] for row in first["actions"]] == [
        "obs-0002",
        "obs-0003",
        "obs-0004",
    ]


def test_a_refused_action_stops_the_rest_of_its_batch(tmp_path: Path) -> None:
    fake = FakeDesktop(tmp_path / "attempt")
    outside = {"kind": "click", "x": 1280, "y": 0}
    provider = ScriptedProvider([batch(CLICK, outside, DONE), action(DONE)])
    summary = run(provider, fake, surface=XFCE)
    assert len(fake.dispatched()) == 1
    assert (summary["actions"], summary["rejected_actions"]) == (3, 1)
    done, refused, skipped = (m["content"] for m in provider.seen[1][-4:-1])
    assert "operation_returned" in done
    assert refused.startswith("rejected:") and skipped.startswith("not run:")


def test_every_action_of_a_batch_counts_towards_the_limit(tmp_path: Path) -> None:
    fake = FakeDesktop(tmp_path / "attempt")
    provider = ScriptedProvider([batch(CLICK, TYPE), batch(CLICK, TYPE)])
    summary = run(provider, fake, surface=XFCE, action_limit=3)
    assert summary["stop_reason"] == "action_limit"
    assert (summary["decisions"], summary["actions"]) == (2, 3)
    assert len(fake.dispatched()) == 3


@pytest.mark.parametrize(
    ("surface", "size"), [(XFCE, 6), (desktop_agent.FULL_ONE_ACTION, 2)]
)
def test_a_batch_that_is_too_large_does_nothing(
    tmp_path: Path, surface: desktop_agent.Surface, size: int
) -> None:
    fake = FakeDesktop(tmp_path / "attempt")
    provider = ScriptedProvider([batch(*[CLICK] * size), action(DONE)])
    summary = run(provider, fake, surface=surface)
    assert summary["rejected_actions"] == 1
    assert fake.dispatched() == []


def test_an_input_that_times_out_ends_its_batch(tmp_path: Path) -> None:
    fake = FakeDesktop(tmp_path / "attempt", hang=True)
    fake.executor.timeout = 0.05
    summary = run(ScriptedProvider([batch(CLICK, CLICK)]), fake, surface=XFCE)
    assert summary["stop_reason"] == "executor_error"
    assert len(fake.dispatched()) == 1
