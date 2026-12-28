"""No database: canonical reference and snapshot service behavior."""

import asyncio
from typing import Any

from chatter.forwarding import (
    build_message_link,
    build_source,
    resolve_delivery_link,
    snapshot_projection,
)
from chatter.models import Channel, Member, Message, User


class Result:
    def __init__(self, value: object) -> None:
        self.value = value

    def first(self) -> object:
        return self.value


class Session:
    def __init__(self, channel: Channel, user: User, message: Message) -> None:
        self.channel, self.user, self.message = channel, user, message
        self.member = True
        self.reply = True

    async def get(self, model: type, key: object, **_kwargs: object) -> object:
        if model is Channel:
            return self.channel
        if model is Member:
            return (
                Member(channel_id=self.channel.id, user_id=self.user.id)
                if self.member
                else None
            )
        if model is Message:
            return self.message
        if model is User:
            return self.user
        return None

    async def exec(self, query: Any) -> Result:
        column = str(query.selected_columns[0])
        return Result(
            self.message.deleted
            if column.endswith("deleted")
            else (42 if self.reply else None)
        )


def test_canonical_root_and_flattened_provenance() -> None:
    async def run() -> None:
        user = User(id="U1", name="ana", real_name="Ana")
        channel = Channel(id="C1", name="general", created=0, creator=user.id)
        message = Message(channel_id="C1", ts=123000000, user_id=user.id, text="body")
        # A stand-in with only the two calls these helpers make.
        session: Any = Session(channel, user, message)
        ref, immediate = await build_source(
            session, user, "C1", "123.000000", immediate=True
        )
        link = await build_message_link(session, user, "C1", "123.000000")
        assert ref["source_thread_ts"] is None and "?" not in ref["permalink"]
        assert (
            immediate["thread_ts"] == "123.000000"
            and "?thread_ts=" in immediate["permalink"]
        )
        assert link["preview"] is not None
        assert (
            link["preview"]["thread_ts"] is None and link["label"] == "Ana in #general"
        )
        message.text = "current"
        resolved, quote = await resolve_delivery_link(session, user, link)
        assert quote is not None
        assert resolved["preview"] is None and quote["text"] == "current"
        assert link["preview"]["text"] == "body"
        message.text = ""
        message.forward_snapshot = immediate
        link = await build_message_link(session, user, "C1", "123.000000")
        assert link["source_channel"] == "C1" and link["preview"] == immediate
        assert link["preview"] is not immediate
        message.text = "outer"
        _, outer = await build_source(
            session, user, "C1", "123.000000", immediate=False
        )
        assert outer["text"] == "outer" and outer["thread_ts"] is None
        message.thread_ts = 120000000
        child = await build_message_link(session, user, "C1", "123.000000")
        assert child["source_thread_ts"] == "120.000000"
        assert "?thread_ts=120.000000&cid=C1" in child["permalink"]
        message.deleted = True
        resolved, quote = await resolve_delivery_link(session, user, link)
        assert (
            quote is None
            and resolved["label"] == "Private message"
            and resolved["preview"] is None
        )
        projected = await snapshot_projection(session, user, immediate)
        assert projected["origin_deleted"] is True and projected["text"] == "body"
        cached = await snapshot_projection(session, user, immediate, cached=True)
        assert cached["origin_deleted"] is False and cached["text"] == "body"
        link["preview_enabled"] = False
        resolved, quote = await resolve_delivery_link(session, user, link)
        assert (
            resolved["preview"] is None
            and quote is None
            and resolved["label"] == link["label"]
        )

    asyncio.run(run())
