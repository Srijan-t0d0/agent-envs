from dataclasses import asdict

import pytest

from harness.model_server import ModelServer
from rollout_engine.settings import AgentSettings

SERVER = ModelServer(url="http://host:8000/v1", model="policy")


def test_only_paid_models_need_approval() -> None:
    AgentSettings(kind="tools", model_server=SERVER)
    with pytest.raises(ValueError, match="costs money"):
        AgentSettings(kind="tools", model="vendor/model")


def test_a_model_server_survives_being_saved() -> None:
    agent = AgentSettings(kind="tools", model_server=SERVER)
    assert AgentSettings.read(asdict(agent)) == agent
