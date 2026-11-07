"""Atomic private-channel replacement, through the authenticated UI endpoint."""

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlmodel import Session, select

from chatter.models import Channel, Member, Message
from chatter.ui import create_ui_app


def test_replace_private_channel(world_url: str) -> None:
    engine = create_engine(world_url)
    try:
        with Session(engine) as session:
            session.add(
                Channel(
                    id="COLLISION",
                    name="leads-archived",
                    is_private=False,
                    created=0,
                    creator="U0000ANA",
                )
            )
            session.commit()
        with TestClient(create_ui_app(world_url)) as client:
            path = "/ui/replace-private-channel"
            payload = {"channel": "C0000LDS", "users": ["U0000BEN", "U0000CHO"]}
            assert client.post(path, json=payload).status_code == 401
            assert (
                client.post(
                    path, json=payload, headers={"Authorization": "Bearer bad"}
                ).status_code
                == 401
            )
            noncreator = client.post(
                path, json=payload, headers={"Authorization": "Bearer xoxp-dia"}
            )
            assert noncreator.json()["error"] == "not_authorized"
            outsider = client.post(
                path, json=payload, headers={"Authorization": "Bearer xoxp-ben"}
            )
            assert outsider.json()["error"] == "channel_not_found"
            rejected = client.post(
                path,
                json={**payload, "users": ["U0000BEN", "UNKNOWN"]},
                headers={"Authorization": "Bearer xoxp-ana"},
            )
            assert rejected.json()["error"] == "user_not_found"
            with Session(engine) as session:
                old = session.get(Channel, "C0000LDS")
                assert old and old.name == "leads" and not old.is_archived
                assert (
                    len(
                        session.exec(
                            select(Channel).where(Channel.name == "leads")
                        ).all()
                    )
                    == 1
                )
            response = client.post(
                path, json=payload, headers={"Authorization": "Bearer xoxp-ana"}
            )
            assert response.status_code == 200
            body = response.json()
            assert body["ok"] is True and body["archived"]["id"] == "C0000LDS"
            new_id = body["channel"]["id"]
            assert new_id != "C0000LDS"
        with Session(engine) as session:
            old = session.get(Channel, "C0000LDS")
            new = session.get(Channel, new_id)
            assert old and old.is_archived and old.name == "leads-archived-2"
            assert (
                new and new.name == "leads" and new.is_private and not new.is_archived
            )
            assert set(
                session.exec(
                    select(Member.user_id).where(Member.channel_id == new_id)
                ).all()
            ) == {"U0000ANA", "U0000DIA", "U0000BEN", "U0000CHO"}
            assert (
                len(
                    session.exec(
                        select(Message).where(Message.channel_id == "C0000LDS")
                    ).all()
                )
                == 2
            )
            assert (
                session.exec(select(Message).where(Message.channel_id == new_id)).all()
                == []
            )
    finally:
        engine.dispose()


def test_replace_rolls_back_write_failure(world_url: str) -> None:
    engine = create_engine(world_url)
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "CREATE FUNCTION fail_new_member() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN IF NEW.channel_id <> 'C0000LDS' THEN RAISE EXCEPTION 'injected failure'; END IF; RETURN NEW; END $$"
                )
            )
            connection.execute(
                text(
                    "CREATE TRIGGER fail_new_member BEFORE INSERT ON member FOR EACH ROW EXECUTE FUNCTION fail_new_member()"
                )
            )
        with TestClient(
            create_ui_app(world_url), raise_server_exceptions=False
        ) as client:
            response = client.post(
                "/ui/replace-private-channel",
                json={"channel": "C0000LDS", "users": ["U0000BEN"]},
                headers={"Authorization": "Bearer xoxp-ana"},
            )
            assert response.status_code == 500
        with Session(engine) as session:
            old = session.get(Channel, "C0000LDS")
            assert old and old.name == "leads" and not old.is_archived
            assert (
                len(session.exec(select(Channel).where(Channel.name == "leads")).all())
                == 1
            )
            assert (
                session.exec(
                    select(Channel).where(Channel.name == "leads-archived")
                ).all()
                == []
            )
            assert set(
                session.exec(
                    select(Member.user_id).where(Member.channel_id == old.id)
                ).all()
            ) == {"U0000ANA", "U0000DIA"}
    finally:
        engine.dispose()
