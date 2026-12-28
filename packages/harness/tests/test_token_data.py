import asyncio
from typing import Any

import httpx
import pytest

from harness.model_server import ModelServerProvider
from harness.token_data import TokenDataError


def response(**changes: Any) -> dict[str, Any]:
    """What vLLM returns for logprobs=true and return_token_ids=true."""
    choice = {
        "message": {"role": "assistant", "content": "ok"},
        "token_ids": [7, 8],
        "logprobs": {"content": [{"logprob": -0.5}, {"logprob": 0}]},
    }
    body: dict[str, Any] = {"prompt_token_ids": [1, 2, 3]}
    for name, value in changes.items():
        (choice if name in choice else body)[name] = value
    return {**body, "choices": [choice]}


async def ask(body: dict[str, Any]) -> ModelServerProvider:
    async with httpx.AsyncClient(
        base_url="https://example.test",
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=body)),
    ) as http:
        provider = ModelServerProvider(http, "policy", record_tokens=True)
        await provider.complete([], [])
        return provider


def test_tokens_are_kept_with_their_call() -> None:
    (call,) = asyncio.run(ask(response())).calls
    assert call["tokens"] == {
        "prompt_token_ids": [1, 2, 3],
        "reply_token_ids": [7, 8],
        "reply_logprobs": [-0.5, 0.0],
    }


@pytest.mark.parametrize(
    ("body", "problem"),
    [
        (response(prompt_token_ids=None), "no prompt_token_ids"),
        (response(token_ids=None), "no token_ids"),
        (response(token_ids=[]), "no token_ids"),
        (response(logprobs=None), "no logprobs"),
        (response(token_ids=[7]), "1 reply tokens but 2 logprobs"),
        (
            response(logprobs={"content": [{"logprob": -0.5}, {"logprob": -9999.0}]}),
            "without its logprob",
        ),
    ],
)
def test_missing_or_mismatched_tokens_are_an_error(
    body: dict[str, Any], problem: str
) -> None:
    with pytest.raises(TokenDataError, match=problem):
        asyncio.run(ask(body))
