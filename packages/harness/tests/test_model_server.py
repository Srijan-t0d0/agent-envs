import pytest

from harness.model_server import ModelServer


@pytest.mark.parametrize(
    "url",
    [
        "http://user:synthetic-password@host:8000/v1",
        "http://host:8000/v1?api_key=synthetic",
        "host:8000/v1",
    ],
)
def test_a_url_with_a_key_in_it_is_refused(url: str) -> None:
    with pytest.raises(ValueError):
        ModelServer(url=url, model="policy")


def test_a_key_cannot_be_a_setting() -> None:
    settings = {"url": "http://host:8000/v1", "model": "policy", "api_key": "synthetic"}
    with pytest.raises(ValueError, match="unknown"):
        ModelServer.read(settings)
