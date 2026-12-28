"""The exact tokens behind one reply, which a trainer needs to learn from it.

The field names are vLLM's. Its chat completions return token IDs when asked with
return_token_ids, and OpenAI's logprobs option adds one log-probability per reply token.
"""

import math
from dataclasses import dataclass
from typing import Any

from harness.openrouter import ProviderError

REQUEST = {"logprobs": True, "return_token_ids": True}
# vLLM sends this in place of a log-probability that it does not have.
UNKNOWN_LOGPROB = -9999.0


class TokenDataError(ProviderError):
    """The server was asked for token data and did not return all of it."""


@dataclass(frozen=True, kw_only=True)
class TokenData:
    prompt_token_ids: list[int]
    reply_token_ids: list[int]
    reply_logprobs: list[float]


def read_token_data(response: dict[str, Any]) -> TokenData:
    choice = response["choices"][0]
    prompt_token_ids = read_ids(response, "prompt_token_ids")
    reply_token_ids = read_ids(choice, "token_ids")
    rows = (choice.get("logprobs") or {}).get("content")
    if not isinstance(rows, list):
        raise TokenDataError("the model server returned no logprobs")
    if len(rows) != len(reply_token_ids):
        raise TokenDataError(
            f"the model server returned {len(reply_token_ids)} reply tokens "
            f"but {len(rows)} logprobs"
        )
    return TokenData(
        prompt_token_ids=prompt_token_ids,
        reply_token_ids=reply_token_ids,
        reply_logprobs=[read_logprob(row) for row in rows],
    )


def read_ids(source: dict[str, Any], name: str) -> list[int]:
    ids = source.get(name)
    if not isinstance(ids, list) or not ids or any(type(one) is not int for one in ids):
        raise TokenDataError(f"the model server returned no {name}")
    return ids


def read_logprob(row: Any) -> float:
    value = row.get("logprob") if isinstance(row, dict) else None
    if (
        not isinstance(value, (int, float))
        or not math.isfinite(value)
        or value <= UNKNOWN_LOGPROB
    ):
        raise TokenDataError("the model server returned a token without its logprob")
    return float(value)
