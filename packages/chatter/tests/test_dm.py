"""Direct-message persistence, idempotence and membership boundaries."""

from typing import Any

from fastapi.testclient import TestClient
from sqlmodel import Session, create_engine, select

from chatter.models import Channel, Member, Message


def test_prevent_creation_resolves_without_writes(
    client: TestClient, world_url: str
) -> None:
    def open_dm(users: str, **args: object) -> dict[str, Any]:
        result: dict[str, Any] = client.post(
            "/api/conversations.open",
            headers={"Authorization": "Bearer xoxp-ana"},
            json={"users": users, **args},
        ).json()
        return result

    engine = create_engine(world_url)
    with Session(engine) as session:
        before_channels = len(session.exec(select(Channel)).all())
        before_members = len(session.exec(select(Member)).all())
    assert open_dm("U0000BEN", prevent_creation=True)["error"] == "channel_not_found"
    with Session(engine) as session:
        assert len(session.exec(select(Channel)).all()) == before_channels
        assert len(session.exec(select(Member)).all()) == before_members
    channel = open_dm("U0000BEN")["channel"]["id"]
    assert open_dm("U0000BEN", prevent_creation=True)["channel"]["id"] == channel
    with Session(engine) as session:
        assert len(session.exec(select(Channel)).all()) == before_channels + 1
        assert len(session.exec(select(Member)).all()) == before_members + 2
    engine.dispose()


def test_dm_round_trip(client: TestClient, world_url: str) -> None:
    def call(token: str, method: str, **args: object) -> dict[str, Any]:
        result: dict[str, Any] = client.post(
            f"/api/{method}", headers={"Authorization": f"Bearer {token}"}, json=args
        ).json()
        return result

    assert (
        call("xoxp-ana", "conversations.open", users="U0000BEN,U0000CHO", return_im=[])[
            "error"
        ]
        == "invalid_arguments"
    )
    with Session(create_engine(world_url)) as session:
        assert (
            session.exec(
                select(Channel).where(Channel.dm_key == "U0000ANA,U0000BEN,U0000CHO")
            ).first()
            is None
        )
    opened = call(
        "xoxp-ana", "conversations.open", users="U0000BEN,U0000CHO", return_im=True
    )
    assert opened["ok"] and opened["channel"]["is_mpim"]
    channel = opened["channel"]["id"]
    again = call("xoxp-ben", "conversations.open", users="U0000CHO,U0000ANA")
    assert again["channel"]["id"] == channel and again["already_open"]
    assert (
        call("xoxp-dia", "conversations.history", channel=channel)["error"]
        == "channel_not_found"
    )
    assert channel not in {
        item["id"]
        for item in call("xoxp-dia", "conversations.list", types="mpim")["channels"]
    }
    assert (
        call("xoxp-ben", "conversations.list", types="mpim")["channels"][0]["id"]
        == channel
    )
    posted = call("xoxp-ana", "chat.postMessage", channel=channel, text="group test")
    assert (
        call("xoxp-ben", "conversations.history", channel=channel)["messages"][0][
            "text"
        ]
        == "group test"
    )
    assert call(
        "xoxp-cho",
        "chat.postMessage",
        channel=channel,
        text="reply",
        thread_ts=posted["ts"],
    )["ok"]
    assert call(
        "xoxp-ben",
        "reactions.add",
        channel=channel,
        timestamp=posted["ts"],
        name="wave",
    )["ok"]
    assert (
        len(
            call("xoxp-ana", "conversations.replies", channel=channel, ts=posted["ts"])[
                "messages"
            ]
        )
        == 2
    )
    one = call("xoxp-ana", "conversations.open", users="U0000BEN", return_im=True)
    assert one["channel"]["is_im"] and one["channel"]["user"] == "U0000BEN"
    assert (
        call("xoxp-ben", "conversations.open", users="U0000ANA")["channel"]["id"]
        == one["channel"]["id"]
    )
    assert (
        call("xoxp-dia", "conversations.open", channel=one["channel"]["id"])["error"]
        == "channel_not_found"
    )
    assert (
        call("xoxp-ana", "conversations.open", users="missing")["error"]
        == "user_not_found"
    )
    assert (
        call("xoxp-ana", "conversations.open", users="U0000DIA", prevent_creation=True)[
            "error"
        ]
        == "channel_not_found"
    )
    self_dm = call("xoxp-ana", "conversations.open", users="U0000ANA", return_im=True)
    assert self_dm["channel"]["is_im"] and self_dm["channel"]["user"] == "U0000ANA"
    with Session(create_engine(world_url)) as session:
        assert (
            len(
                session.exec(
                    select(Channel).where(
                        Channel.dm_key == "U0000ANA,U0000BEN,U0000CHO"
                    )
                ).all()
            )
            == 1
        )
        assert set(
            session.exec(
                select(Member.user_id).where(Member.channel_id == channel)
            ).all()
        ) == {"U0000ANA", "U0000BEN", "U0000CHO"}
        assert (
            len(
                session.exec(select(Message).where(Message.channel_id == channel)).all()
            )
            == 2
        )
