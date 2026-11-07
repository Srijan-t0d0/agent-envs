"""User directory reads use the authoritative world, including deleted users."""

from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlmodel import Session, create_engine, select

from chatter.models import User


def test_invited_user_projection(client: TestClient, world_url: str) -> None:
    engine = create_engine(world_url)
    headers = {"Authorization": "Bearer xoxp-ana"}
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO \"user\" (id, name, real_name, is_bot, deleted) VALUES ('UTEST', 'test', 'Test', false, false)"
                )
            )
            assert not connection.execute(
                text("SELECT is_invited_user FROM \"user\" WHERE id = 'UTEST'")
            ).scalar_one()
            assert not connection.execute(
                text('SELECT is_invited_user FROM "user" WHERE id = :id'),
                {"id": "U0000BEN"},
            ).scalar_one()
            connection.execute(
                text('UPDATE "user" SET is_invited_user = true WHERE id = :id'),
                {"id": "U0000BEN"},
            )
        info = client.get(
            "/api/users.info", headers=headers, params={"user": "U0000BEN"}
        ).json()["user"]
        listed = client.get("/api/users.list", headers=headers).json()["members"]
        assert info["is_invited_user"] is True
        assert next(user for user in listed if user["id"] == "U0000BEN") == info
        assert all(
            "is_invited_user" not in user for user in listed if user["id"] != "U0000BEN"
        )
        assert (
            "is_invited_user"
            not in client.get(
                "/api/users.info", headers=headers, params={"user": "U0000ANA"}
            ).json()["user"]
        )
        assert client.post(
            "/api/conversations.open", headers=headers, json={"users": "U0000BEN"}
        ).json()["ok"]
        with engine.begin() as connection:
            connection.execute(
                text('UPDATE "user" SET is_invited_user = false WHERE id = :id'),
                {"id": "U0000BEN"},
            )
        assert (
            "is_invited_user"
            not in client.get(
                "/api/users.info", headers=headers, params={"user": "U0000BEN"}
            ).json()["user"]
        )
    finally:
        engine.dispose()


def test_user_directory_and_pagination(client: TestClient, world_url: str) -> None:
    engine = create_engine(world_url)
    try:
        with Session(engine) as session:
            rows = list(session.exec(select(User).order_by(User.id)).all())
            rows[-1].deleted = True
            rows[-1].display_name = "Independent display name"
            rows[-1].title = "Engineer"
            rows[-1].email = "test@example.test"
            rows[-1].status_text = "Working"
            session.add(rows[-1])
            session.commit()
            expected = [
                (row.id, row.name, row.real_name, row.is_bot, row.deleted)
                for row in rows
            ]
        headers = {"Authorization": "Bearer xoxp-ana"}
        cursor = ""
        actual: list[tuple[str, str, str, bool, bool]] = []
        while True:
            response = client.get(
                "/api/users.list",
                headers=headers,
                params={"limit": 1, "cursor": cursor},
            ).json()
            assert response["ok"]
            actual.extend(
                (u["id"], u["name"], u["real_name"], u["is_bot"], u["deleted"])
                for u in response["members"]
            )
            cursor = response["response_metadata"]["next_cursor"]
            if not cursor:
                break
        assert actual == expected
        assert client.get(
            "/api/users.list", headers=headers, params={"cursor": "invalid"}
        ).json() == {"ok": False, "error": "invalid_cursor"}
        info = client.get(
            "/api/users.info", headers=headers, params={"user": rows[-1].id}
        ).json()
        assert info["user"]["deleted"] is True
        assert info["user"]["profile"]["real_name"] == rows[-1].real_name
        assert info["user"]["profile"]["display_name"] == "Independent display name"
        assert info["user"]["profile"]["title"] == "Engineer"
        assert info["user"]["profile"]["email"] == "test@example.test"
        assert info["user"]["profile"]["status_text"] == "Working"
        assert client.get(
            "/api/users.info", headers=headers, params={"user": "missing"}
        ).json() == {"ok": False, "error": "user_not_found"}
        assert client.get("/api/users.info").json() == {
            "ok": False,
            "error": "not_authed",
        }
    finally:
        engine.dispose()
