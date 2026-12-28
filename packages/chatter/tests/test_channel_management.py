"""Channel writes, privacy and independent persistence checks."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, create_engine, select
from sqlmodel.ext.asyncio.session import AsyncSession

from chatter import channel_events, channel_management
from chatter.models import Channel, Member, Message, User


def call(
    client: TestClient, method: str, token: str = "xoxp-ana", **args: Any
) -> dict[str, Any]:
    result: dict[str, Any] = client.post(
        f"/api/conversations.{method}",
        headers={"Authorization": f"Bearer {token}"},
        json=args,
    ).json()
    return result


def test_channel_lifecycle(client: TestClient, world_url: str) -> None:
    created = call(client, "create", name="new-project", is_private=True)["channel"]
    channel = created["id"]
    assert created["is_member"] and created["is_private"]
    assert (
        call(client, "info", "xoxp-ben", channel=channel)["error"]
        == "channel_not_found"
    )
    assert (
        call(client, "join", "xoxp-ben", channel=channel)["error"]
        == "channel_not_found"
    )
    assert call(client, "invite", channel=channel, users="U0000BEN")["ok"]
    assert call(client, "setTopic", "xoxp-ben", channel=channel, topic="Plan")["ok"]
    assert call(client, "setPurpose", channel=channel, purpose="Work")["ok"]
    # Slack default: any member may rename; #general stays with its creator/admins.
    assert call(client, "rename", "xoxp-ben", channel=channel, name="other")["ok"]
    assert (
        call(client, "rename", "xoxp-ben", channel="C0000GEN", name="x")["error"]
        == "not_authorized"
    )
    assert call(client, "rename", channel=channel, name="renamed")["ok"]
    info = call(client, "info", channel=channel)["channel"]
    listed = next(
        c
        for c in call(client, "list", types="private_channel")["channels"]
        if c["id"] == channel
    )
    assert (
        info["topic"]
        == listed["topic"]
        == {"value": "Plan", "creator": "U0000BEN", "last_set": 1793448000}
    )
    assert info["purpose"]["value"] == listed["purpose"]["value"] == "Work"
    assert call(client, "archive", channel=channel)["ok"]
    assert (
        call(client, "invite", channel=channel, users="U0000CHO")["error"]
        == "is_archived"
    )
    assert call(client, "archive", channel=channel)["error"] == "already_archived"
    assert call(client, "unarchive", channel=channel)["ok"]
    assert call(client, "leave", "xoxp-ben", channel=channel)["ok"]
    assert (
        call(client, "info", "xoxp-ben", channel=channel)["error"]
        == "channel_not_found"
    )
    engine = create_engine(world_url)
    try:
        with Session(engine) as session:
            row = session.get(Channel, channel)
            assert row is not None and (
                row.name,
                row.topic,
                row.purpose,
                row.is_archived,
            ) == ("renamed", "Plan", "Work", False)
            assert set(
                session.exec(
                    select(Member.user_id).where(Member.channel_id == channel)
                ).all()
            ) == {"U0000ANA"}
    finally:
        engine.dispose()


def test_metadata_event_failure_rolls_back(
    client: TestClient, world_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    channel = call(client, "create", name="rollback-test")["channel"]["id"]
    original = channel_events.add_metadata_event

    async def fail_after_event(
        session: AsyncSession,
        channel: Channel,
        user: User,
        subtype: str,
        old: str,
        new: str,
    ) -> None:
        await original(session, channel, user, subtype, old, new)
        await session.flush()
        raise RuntimeError("injected event failure")

    monkeypatch.setattr(channel_management, "add_metadata_event", fail_after_event)
    with pytest.raises(RuntimeError, match="injected event failure"):
        call(client, "rename", channel=channel, name="not-committed")
    with pytest.raises(RuntimeError, match="injected event failure"):
        call(client, "setTopic", channel=channel, topic="not-committed")
    engine = create_engine(world_url)
    try:
        with Session(engine) as session:
            row = session.get(Channel, channel)
            assert row is not None and row.name == "rollback-test" and row.topic == ""
            assert not session.exec(
                select(Message).where(Message.channel_id == channel)
            ).all()
    finally:
        engine.dispose()


def test_validation_and_atomic_invites(client: TestClient, world_url: str) -> None:
    channel = call(client, "create", name="public-project")["channel"]["id"]
    for name, error in [
        ("A", "invalid_name_specials"),
        ("-", "invalid_name_punctuation"),
        ("a" * 81, "invalid_name_maxlength"),
        ("general", "name_taken"),
    ]:
        assert call(client, "create", name=name)["error"] == error
    engine = create_engine(world_url)
    try:
        with Session(engine) as session:
            recipient = session.get(User, "U0000DIA")
            assert recipient is not None
            recipient.deleted = True
            session.add(recipient)
            session.commit()
        for users, error in [
            ("U0000BEN,bad", "user_not_found"),
            ("U0000BEN,U0000DIA", "user_disabled"),
            ("U0000BEN,U0000ANA", "cant_invite_self"),
        ]:
            assert (
                call(client, "invite", channel=channel, users=users)["error"] == error
            )
        with Session(engine) as session:
            assert list(
                session.exec(
                    select(Member.user_id).where(Member.channel_id == channel)
                ).all()
            ) == ["U0000ANA"]
        assert call(
            client, "invite", channel=channel, users="U0000BEN,bad", force=True
        )["ok"]
        with Session(engine) as session:
            assert session.get(Member, (channel, "U0000BEN")) is not None
            assert session.get(Member, (channel, "bad")) is None
        assert (
            call(client, "setTopic", channel=channel, topic="x" * 251)["error"]
            == "too_long"
        )
        assert call(client, "setPurpose", channel=channel, purpose="")["ok"]
        assert call(client, "join", "xoxp-cho", channel=channel)["ok"]
        assert (
            call(client, "join", "xoxp-cho", channel=channel)["warning"]
            == "already_in_channel"
        )
        assert call(client, "leave", "xoxp-cho", channel=channel)["ok"]
        assert call(client, "leave", "xoxp-cho", channel=channel)["not_in_channel"]
        assert (
            call(client, "leave", channel="C0000GEN")["error"] == "cant_leave_general"
        )
        assert call(client, "unarchive", "xoxp-cho", channel="C0000OLD")["ok"]
        with Session(engine) as session:
            assert session.get(Member, ("C0000OLD", "U0000CHO")) is not None
    finally:
        engine.dispose()


def test_public_preview_and_membership_events(client: TestClient) -> None:
    channel = call(client, "create", name="preview-me")["channel"]["id"]
    # Non-member users can read a public channel (Slack preview); bots cannot.
    assert call(client, "history", "xoxp-ben", channel=channel)["ok"]
    assert (
        call(client, "history", "xoxb-opsbot", channel=channel)["error"]
        == "not_in_channel"
    )
    secret = call(client, "create", name="preview-secret", is_private=True)["channel"][
        "id"
    ]
    assert (
        call(client, "history", "xoxp-ben", channel=secret)["error"]
        == "channel_not_found"
    )
    assert call(client, "join", "xoxp-ben", channel=channel)["ok"]
    assert call(client, "invite", channel=channel, users="U0000CHO")["ok"]
    assert call(client, "leave", "xoxp-ben", channel=channel)["ok"]
    assert call(client, "archive", channel=channel)["ok"]
    events = call(client, "history", channel=channel)["messages"]
    assert [(e["subtype"], e["user"], e.get("inviter")) for e in reversed(events)] == [
        ("channel_join", "U0000BEN", None),
        ("channel_join", "U0000CHO", "U0000ANA"),
        ("channel_leave", "U0000BEN", None),
        ("channel_archive", "U0000ANA", None),
    ]
    assert events[0]["text"] == "<@U0000ANA> archived the channel"
