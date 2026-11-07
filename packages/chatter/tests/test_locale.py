"""Locale projections use persisted values and explicit opt-in."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlmodel import create_engine


@pytest.mark.parametrize(
    "method,key",
    [
        ("users.info", "user"),
        ("users.list", "members"),
        ("conversations.info", "channel"),
    ],
)
def test_locale_flags_and_persistence(
    client: TestClient, world_url: str, method: str, key: str
) -> None:
    engine = create_engine(world_url)
    try:
        with engine.begin() as connection:
            assert connection.execute(
                text('SELECT DISTINCT locale FROM "user"')
            ).scalars().all() == ["en-US"]
            assert connection.execute(
                text("SELECT DISTINCT locale FROM channel")
            ).scalars().all() == ["en-US"]
            connection.execute(
                text(
                    "INSERT INTO \"user\" (id, name, real_name, is_bot, deleted) VALUES ('UTEST', 'test', 'Test', false, false)"
                )
            )
            assert (
                connection.execute(
                    text("SELECT locale FROM \"user\" WHERE id = 'UTEST'")
                ).scalar_one()
                == "en-US"
            )
            connection.execute(
                text('UPDATE "user" SET locale = :locale'), {"locale": "fr-FR"}
            )
            connection.execute(
                text("UPDATE channel SET locale = :locale"), {"locale": "de-DE"}
            )
        headers = {"Authorization": "Bearer xoxp-ana"}
        params = {"channel": "C0000GEN"} if method == "conversations.info" else {}
        expected = "de-DE" if key == "channel" else "fr-FR"
        response = client.get(
            f"/api/{method}",
            headers=headers,
            params={**params, "include_locale": "true"},
        ).json()
        objects = response[key] if key == "members" else [response[key]]
        assert all(obj["locale"] == expected for obj in objects)
        for flag in (None, False, "false", "0"):
            body: dict[str, object] = dict(params)
            if flag is not None:
                body["include_locale"] = flag
            response = client.post(f"/api/{method}", headers=headers, json=body).json()
            assert response["ok"]
            objects = response[key] if key == "members" else [response[key]]
            assert all("locale" not in obj for obj in objects)
        for flag in (True, "true", "1"):
            response = client.post(
                f"/api/{method}",
                headers=headers,
                json={**params, "include_locale": flag},
            ).json()
            assert response["ok"]
            objects = response[key] if key == "members" else [response[key]]
            assert all(obj["locale"] == expected for obj in objects)
            assert all("locale" not in obj.get("profile", {}) for obj in objects)
        invalid_flags: list[object] = [[], {}, 1, "yes", None]
        for invalid_flag in invalid_flags:
            response = client.post(
                f"/api/{method}",
                headers=headers,
                json={**params, "include_locale": invalid_flag},
            ).json()
            assert response == {"ok": False, "error": "invalid_arguments"}
    finally:
        engine.dispose()
