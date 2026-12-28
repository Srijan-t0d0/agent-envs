import json
from pathlib import Path

import pytest

from harness.evidence import observation_message, sanitize
from harness.provider import Message


def test_structural_redaction_preserves_outgoing_data(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Escaped credentials exercise structural redaction without mutating the request.
    secret = 'synthetic-quote-"-slash-\\-credential'
    monkeypatch.setenv("TEST_API_KEY", secret)
    outgoing: Message = {
        "function": {"arguments": json.dumps({"kind": "type", "text": secret})},
        "password": "synthetic password",
        "cost": float("nan"),
    }
    redacted = sanitize(outgoing)
    assert secret in json.loads(outgoing["function"]["arguments"])["text"]
    assert json.loads(redacted["function"]["arguments"])["text"] == "[REDACTED]"
    assert redacted["password"] == "[REDACTED]"
    assert redacted["cost"] is None
    assert "synthetic-quote" not in json.dumps(redacted, allow_nan=False)


@pytest.mark.parametrize(
    "ident", ["../private", "obs-0001/../../private", "obs--1", "obs-1"]
)
def test_image_reference_cannot_escape_directory(tmp_path: Path, ident: str) -> None:
    # Reject malformed IDs before they can select files outside the evidence directory.
    with pytest.raises(ValueError, match="invalid observation ID"):
        observation_message(tmp_path, ident)
