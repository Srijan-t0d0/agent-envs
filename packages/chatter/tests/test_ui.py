"""UI bootstrap and disposable development launcher contracts."""

import os
import signal
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import Mock, call
from uuid import uuid4

import pytest
import uvicorn
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlmodel import Session

from chatter import dev, identity, seed
from chatter.api import METHODS, create_app
from chatter.models import User, WorldMeta
from chatter.ui import create_ui_app
from chatter.world import drop_world


@pytest.fixture
def ui_client(world_url: str) -> Iterator[TestClient]:
    with TestClient(create_ui_app(world_url)) as client:
        yield client


def test_bootstrap_public_users(ui_client: TestClient) -> None:
    response = ui_client.get(
        "/ui/bootstrap", headers={"Authorization": "Bearer xoxp-ben"}
    )
    assert response.status_code == 200
    body = response.json()
    body["users"].sort(key=lambda user: user["id"])
    assert body == {
        "world_time": seed.CLOCK_US // 1_000_000,
        "current_user_id": "U0000BEN",
        "recent_channels": ["C0000ENG", "C0000GEN", "C0000RND", "C0000OLD"],
        "emoji_names": sorted(seed.EMOJI),
        "starred_channels": [],
        "muted_channels": [],
        "channel_notifications": {},
        "preferences": {
            "theme": "dark",
            "name_display": "real_name",
            "time_format": "12h",
            "notifications": "mentions",
            "mark_read": "where_left",
            "enter_behavior": "send",
            "vip_users": [],
            "timezone": "UTC",
            # Parity2 B5 preferences.
            **identity.DEFAULT_PREFERENCES,
            **identity.FLAGS,
            "home_show": identity.DEFAULT_HOME,
            "keywords": "",
        },
        "users": [
            {
                "id": uid,
                "name": name,
                "real_name": real_name,
                "display_name": name,
                "is_bot": is_bot,
                "deleted": False,
                "title": "",
                "pronouns": "",
                "status_text": "",
                "status_emoji": "",
                "status_expiration": 0,
                "presence": "auto",
                "dnd_snooze_until": 0,
            }
            for uid, name, real_name, is_bot in seed.USERS
        ],
    }
    assert all(token not in response.text for token in seed.TOKENS)
    assert "C0000LDS" not in response.text
    assert "leads" not in response.text


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": "Basic xoxp-ana"},
        {"Authorization": "Bearer "},
        {"Authorization": "Bearer bad"},
        {"Authorization": "Bearer xoxp-ana\0"},
    ],
)
def test_bootstrap_requires_bearer(
    ui_client: TestClient, headers: dict[str, str]
) -> None:
    response = ui_client.get(
        "/ui/bootstrap", headers=headers, params={"token": "xoxp-ana"}
    )
    assert response.status_code == 401


def test_bootstrap_reads_live_world(ui_client: TestClient, world_url: str) -> None:
    engine = create_engine(world_url)
    try:
        with Session(engine) as session:
            user = session.get(User, "U0000ANA")
            assert user is not None
            user.real_name = "Changed name"
            user.display_name = "Distinct display"
            user.email = "private@example.test"
            user.phone = "private-phone"
            user.deleted = True
            clock = session.get(WorldMeta, "clock_us")
            assert clock is not None
            clock.value = str(seed.CLOCK_US + 120_000_000)
            session.add_all([user, clock])
            session.commit()
    finally:
        engine.dispose()
    response = ui_client.get(
        "/ui/bootstrap", headers={"Authorization": "Bearer xoxp-ben"}
    )
    assert response.status_code == 200
    assert response.json()["world_time"] == seed.CLOCK_US // 1_000_000 + 120
    ana = next(user for user in response.json()["users"] if user["id"] == "U0000ANA")
    assert ana["real_name"] == "Changed name"
    assert ana["display_name"] == "Distinct display"
    assert "private@example.test" not in response.text
    assert "private-phone" not in response.text
    assert ana["deleted"] is True


def test_existing_api_behavior(ui_client: TestClient, world_url: str) -> None:
    assert len(METHODS) == 64
    with TestClient(create_app(world_url)) as original:
        for method in METHODS:
            for headers in (
                {},
                {"Authorization": "Bearer bad"},
                {"Authorization": "Bearer xoxp-ana"},
            ):
                path = f"/api/{method}"
                assert (
                    ui_client.get(path, headers=headers).json()
                    == original.get(path, headers=headers).json()
                )
        assert (
            ui_client.post("/api/auth.test", params={"token": "xoxp-ana"}).json()[
                "user_id"
            ]
            == "U0000ANA"
        )
        assert ui_client.post("/api/auth.test").json() == {
            "ok": False,
            "error": "not_authed",
        }
        assert ui_client.post(
            "/api/auth.test", headers={"Authorization": "Bearer bad"}
        ).json() == {"ok": False, "error": "invalid_auth"}


def test_launcher_owns_one_world(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / "dev_config.json").write_text('{"backend_port": 12001}')
    monkeypatch.setattr(dev, "files", Mock(return_value=tmp_path))
    calls = Mock()
    app = create_app("postgresql+psycopg://unused")
    calls.fresh_world.return_value = "world-url"
    calls.create_ui_app.return_value = app
    monkeypatch.setattr(dev, "fresh_world", calls.fresh_world)
    monkeypatch.setattr(dev, "create_ui_app", calls.create_ui_app)
    monkeypatch.setattr(uvicorn, "run", calls.run)
    previous = signal.getsignal(signal.SIGTERM)

    def check_cleanup_handler(url: str) -> None:
        assert signal.getsignal(signal.SIGTERM) is dev._exit_on_sigterm

    calls.drop_world.side_effect = check_cleanup_handler
    monkeypatch.setattr(dev, "drop_world", calls.drop_world)
    dev.main()
    assert signal.getsignal(signal.SIGTERM) == previous
    assert calls.mock_calls == [
        call.fresh_world(),
        call.create_ui_app("world-url"),
        call.run(app, host="127.0.0.1", port=12001),
        call.drop_world("world-url"),
    ]


def test_launcher_cleans_up_on_startup_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    drop = Mock()
    monkeypatch.setattr(dev, "fresh_world", Mock(return_value="world-url"))
    monkeypatch.setattr(dev, "create_ui_app", Mock(return_value=object()))
    monkeypatch.setattr(
        uvicorn, "run", Mock(side_effect=RuntimeError("startup failed"))
    )
    monkeypatch.setattr(dev, "drop_world", drop)
    previous = signal.getsignal(signal.SIGTERM)
    with pytest.raises(RuntimeError, match="startup failed"):
        dev.main()
    assert signal.getsignal(signal.SIGTERM) == previous
    drop.assert_called_once_with("world-url")


def test_launcher_restores_handler_if_cleanup_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(dev, "fresh_world", Mock(return_value="world-url"))
    monkeypatch.setattr(dev, "create_ui_app", Mock(return_value=object()))
    monkeypatch.setattr(uvicorn, "run", Mock())
    monkeypatch.setattr(
        dev, "drop_world", Mock(side_effect=RuntimeError("cleanup failed"))
    )
    previous = signal.getsignal(signal.SIGTERM)
    with pytest.raises(RuntimeError, match="cleanup failed"):
        dev.main()
    assert signal.getsignal(signal.SIGTERM) == previous


@pytest.mark.parametrize("stop_signal", [signal.SIGTERM, signal.SIGINT])
def test_launcher_signal_removes_owned_world(tmp_path: Path, stop_signal: int) -> None:
    world_id = uuid4().hex
    database = f"chatter_world_{world_id}"
    admin_url = make_url(
        os.environ.get(
            "CHATTER_ADMIN_URL",
            "postgresql://postgres:chatter@127.0.0.1:55432/postgres",
        )
    ).set(drivername="postgresql+psycopg")
    world_url = admin_url.set(database=database).render_as_string(hide_password=False)
    engine = create_engine(admin_url)
    # Keep the real launcher and server, but give the test an isolated world and port.
    code = (
        "import runpy, sys, uuid, uvicorn; import chatter.world; "
        "chatter.world.uuid4 = lambda: uuid.UUID(sys.argv[1]); "
        "run = uvicorn.run; "
        "uvicorn.run = lambda app, host, port: run(app, host=host, port=0); "
        "runpy.run_module('chatter.dev', run_name='__main__')"
    )
    log_path = tmp_path / "launcher.log"
    try:
        with log_path.open("wb") as log:
            process = subprocess.Popen(
                [sys.executable, "-c", code, world_id], stdout=log, stderr=log
            )
            try:
                deadline = time.monotonic() + 30
                while time.monotonic() < deadline:
                    if b"Uvicorn running on" in log_path.read_bytes():
                        break
                    assert process.poll() is None, log_path.read_text()
                    time.sleep(0.05)
                else:
                    pytest.fail(f"Launcher did not start: {log_path.read_text()}")
                with engine.connect() as connection:
                    exists = connection.execute(
                        text(
                            "SELECT EXISTS (SELECT FROM pg_database WHERE datname = :name)"
                        ),
                        {"name": database},
                    ).scalar_one()
                assert exists
                process.send_signal(stop_signal)
                process.wait(timeout=15)
                with engine.connect() as connection:
                    exists = connection.execute(
                        text(
                            "SELECT EXISTS (SELECT FROM pg_database WHERE datname = :name)"
                        ),
                        {"name": database},
                    ).scalar_one()
                assert not exists, log_path.read_text()
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait(timeout=15)
    finally:
        try:
            drop_world(world_url)
        finally:
            engine.dispose()
