"""A trainer's call, from its own model server to a graded rollout with token data.

The server replays a fixed script and makes up the token IDs, so no model is needed:
    ROLLOUT_ENGINE_LIVE=docker uv run pytest packages/rollout-engine/tests/test_live_rollouts.py
"""

import asyncio
import json
import os
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from harness.model_server import KEY_NAME, ModelServer
from harness.provider import load_script
from harness.token_data import TokenData
from rollout_engine.rollouts import run_rollouts
from rollout_engine.settings import AgentSettings

pytestmark = pytest.mark.skipif(
    os.environ.get("ROLLOUT_ENGINE_LIVE") != "docker",
    reason="needs Docker and task images",
)
REPOSITORY = Path(__file__).resolve().parents[3]
REPLIES = load_script(REPOSITORY / "evals/good/chatter/post-mcp.json")
KEY = "synthetic-model-server-key"


def token_data(turn: int) -> TokenData:
    return TokenData(
        prompt_token_ids=list(range(10 * (turn + 1))),
        reply_token_ids=[100 + turn, 200 + turn],
        reply_logprobs=[-0.25, -0.5],
    )


class ScriptedServer(BaseHTTPRequestHandler):
    """Answers like vLLM: the turn is the number of replies already in the prompt."""

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.headers["Authorization"] != f"Bearer {KEY}":
            return self.answer(401, {"error": {"message": "wrong key"}})
        turn = sum(message["role"] == "assistant" for message in body["messages"])
        choice = {"index": 0, "message": REPLIES[turn], "finish_reason": "stop"}
        response = {"id": f"request-{turn}", "model": body["model"]}
        if body.get("return_token_ids") and body.get("logprobs"):
            tokens = token_data(turn)
            rows = [{"token": "x", "logprob": one} for one in tokens.reply_logprobs]
            choice |= {
                "token_ids": tokens.reply_token_ids,
                "logprobs": {"content": rows},
            }
            response["prompt_token_ids"] = tokens.prompt_token_ids
        return self.answer(200, {**response, "choices": [choice]})

    def answer(self, status: int, body: object) -> None:
        encoded = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)


@pytest.fixture
def server_url() -> Iterator[str]:
    """The server's address as a container sees it."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), ScriptedServer)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://host.docker.internal:{server.server_port}/v1"
    server.shutdown()
    server.server_close()


def test_a_trainer_gets_a_graded_rollout_with_its_tokens(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, server_url: str
) -> None:
    monkeypatch.setenv(KEY_NAME, KEY)
    server = ModelServer(url=server_url, model="policy", record_tokens=True)
    (rollout,) = asyncio.run(
        run_rollouts(
            [REPOSITORY / "tasks/chatter-post"],
            AgentSettings(kind="tools", model_server=server),
            root=tmp_path,
        )
    )
    assert (rollout.status, rollout.error, rollout.reward) == ("completed", None, 1)
    assert [turn.tokens for turn in rollout.turns] == [token_data(n) for n in range(3)]
    assert rollout.folder.name == rollout.attempt_id
    saved = [path for path in tmp_path.rglob("*") if path.is_file()]
    assert [path for path in saved if KEY.encode() in path.read_bytes()] == []
