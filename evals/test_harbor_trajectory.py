import json
import tempfile
import unittest
from pathlib import Path
from typing import Any

from harbor.models.trajectories import Agent, Trajectory
from harbor_trajectory import write_trajectory


def call(ident: str, name: str, arguments: str) -> dict[str, Any]:
    return {"id": ident, "function": {"name": name, "arguments": arguments}}


def convert(logs: Path, name: str, rows: list[dict[str, Any]], tail: str = "") -> Any:
    log = logs / name
    log.parent.mkdir(exist_ok=True)
    log.write_text("".join(json.dumps(row) + "\n" for row in rows) + tail)
    agent = Agent(name="test", version="1")
    write_trajectory(log, logs, agent=agent, instruction="do it")
    path = logs / "trajectory.json"
    return Trajectory.model_validate_json(path.read_text()) if path.exists() else None


class HarborTrajectoryTest(unittest.TestCase):
    def test_mcp_turns_keep_each_result_with_its_call(self) -> None:
        reply = {
            "content": None,
            "reasoning": "look first",
            "tool_calls": [call("a", "read", '{"id": 1}'), call("b", "read", "nope")],
        }
        usage = {"prompt_tokens": 10, "completion_tokens": 2, "cost": 0.5}
        turn = {
            "turn": 1,
            "reply": reply,
            "results": ["one", "error"],
            "provider_call": {"provider": "host", "usage": usage},
        }
        with tempfile.TemporaryDirectory() as directory:
            # A killed agent leaves its last line half written.
            result = convert(Path(directory), "episode.jsonl", [turn], '{"turn": 2, "r')
        user, step = result.steps
        self.assertEqual((user.source, user.message), ("user", "do it"))
        self.assertEqual(step.reasoning_content, "look first")
        self.assertEqual(step.tool_calls[0].arguments, {"id": 1})
        self.assertEqual(step.tool_calls[1].arguments, {"unparsed": "nope"})
        self.assertEqual(
            [(r.source_call_id, r.content) for r in step.observation.results],
            [("a", "one"), ("b", "error")],
        )
        self.assertEqual(result.final_metrics.total_cost_usd, 0.5)

    def test_screen_decisions_link_the_screenshot_they_led_to(self) -> None:
        rows: list[dict[str, Any]] = [
            {"event": "attempt", "instruction": "click", "system_prompt": "rules"},
            {"event": "observation", "observation_id": "o1", "image": "o1.png"},
            {"event": "observation", "observation_id": "o2", "image": "o2.png"},
            {
                "event": "decision",
                "decision": 1,
                "observation_id": "o1",
                "next_observation_id": "o2",
                "reply": {"tool_calls": [call("a", "computer_action", "{}")]},
                "tool_results": [{"content": "returned"}],
                "provider_call": None,
            },
        ]
        with tempfile.TemporaryDirectory() as directory:
            logs = Path(directory)
            (logs / "browser").mkdir()
            for name in ("o1.png", "o2.png"):
                (logs / "browser" / name).touch()
            result = convert(logs, "browser/trajectory.jsonl", rows)
        self.assertEqual([s.source for s in result.steps], ["system", "user", "agent"])
        screenshot = result.steps[2].observation.results[1].content[0]
        self.assertEqual(screenshot.source.path, "browser/o2.png")
        # Unknown usage stays unknown instead of becoming free.
        self.assertIsNone(result.final_metrics.total_cost_usd)

    def test_an_agent_that_never_acted_has_no_trajectory(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            self.assertIsNone(convert(Path(directory), "episode.jsonl", []))
