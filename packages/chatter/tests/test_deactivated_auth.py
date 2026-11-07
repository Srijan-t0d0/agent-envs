"""Deactivated identities cannot reuse credentials to read or write a world."""

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlmodel import Session

from chatter.api import METHODS
from chatter.models import User
from chatter.ui import create_ui_app


def test_deactivated_credentials_are_rejected(world_url: str) -> None:
    engine = create_engine(world_url)
    try:
        with Session(engine) as session:
            user = session.get(User, "U0000ANA")
            assert user is not None
            user.deleted = True
            session.add(user)
            session.commit()
    finally:
        engine.dispose()

    headers = {"Authorization": "Bearer xoxp-ana"}
    with TestClient(create_ui_app(world_url)) as client:
        for method in METHODS:
            assert client.post(f"/api/{method}", headers=headers, json={}).json() == {
                "ok": False,
                "error": "account_inactive",
            }
        for path in ("/ui/bootstrap", "/ui/history", "/ui/replies"):
            assert client.get(path, headers=headers).status_code == 401
        for path, body in (
            ("/ui/group-name", {"channel": "GTEST", "name": "Blocked"}),
            (
                "/ui/group-send",
                {
                    "channel": "GTEST",
                    "name": "Blocked",
                    "text": "No",
                    "expected_name": "",
                },
            ),
            (
                "/ui/replace-private-channel",
                {"channel": "C0000LDS", "users": ["U0000BEN"]},
            ),
        ):
            assert client.post(path, headers=headers, json=body).status_code == 401
        profile = client.get(
            "/api/users.info",
            headers={"Authorization": "Bearer xoxp-ben"},
            params={"user": "U0000ANA"},
        ).json()
        assert profile["ok"] and profile["user"]["deleted"] is True
