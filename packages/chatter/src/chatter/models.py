"""SQLModel tables for the persisted workspace."""

from typing import Any

from sqlalchemy import JSON, BigInteger, Column, ForeignKeyConstraint, UniqueConstraint
from sqlmodel import Field, SQLModel


class User(SQLModel, table=True):
    id: str = Field(primary_key=True)
    name: str
    real_name: str
    display_name: str = Field(default="", sa_column_kwargs={"server_default": ""})
    title: str = Field(default="", sa_column_kwargs={"server_default": ""})
    phone: str = Field(default="", sa_column_kwargs={"server_default": ""})
    email: str = Field(default="", sa_column_kwargs={"server_default": ""})
    status_text: str = Field(default="", sa_column_kwargs={"server_default": ""})
    status_emoji: str = Field(default="", sa_column_kwargs={"server_default": ""})
    is_bot: bool = False
    deleted: bool = False
    locale: str = Field(default="en-US", sa_column_kwargs={"server_default": "en-US"})
    tz: str = Field(default="UTC", sa_column_kwargs={"server_default": "UTC"})
    tz_label: str = Field(
        default="Coordinated Universal Time",
        sa_column_kwargs={"server_default": "Coordinated Universal Time"},
    )
    tz_offset: int = Field(default=0, sa_column_kwargs={"server_default": "0"})
    is_admin: bool = Field(default=False, sa_column_kwargs={"server_default": "false"})
    is_owner: bool = Field(default=False, sa_column_kwargs={"server_default": "false"})
    is_primary_owner: bool = Field(
        default=False, sa_column_kwargs={"server_default": "false"}
    )
    is_restricted: bool = Field(
        default=False, sa_column_kwargs={"server_default": "false"}
    )
    is_ultra_restricted: bool = Field(
        default=False, sa_column_kwargs={"server_default": "false"}
    )
    is_app_user: bool = Field(
        default=False, sa_column_kwargs={"server_default": "false"}
    )
    is_invited_user: bool = Field(
        default=False, sa_column_kwargs={"server_default": "false"}
    )


class Token(SQLModel, table=True):
    token: str = Field(primary_key=True)
    user_id: str = Field(foreign_key="user.id")


class Channel(SQLModel, table=True):
    id: str = Field(primary_key=True)
    name: str
    is_private: bool = False
    is_archived: bool = False
    created: int
    creator: str = Field(foreign_key="user.id")
    kind: str = "channel"
    dm_key: str | None = Field(default=None, unique=True)
    group_display_name: str = Field(default="", sa_column_kwargs={"server_default": ""})
    locale: str = Field(default="en-US", sa_column_kwargs={"server_default": "en-US"})
    topic: str = Field(default="", sa_column_kwargs={"server_default": ""})
    topic_creator: str = Field(default="", sa_column_kwargs={"server_default": ""})
    topic_last_set: int = Field(default=0, sa_column_kwargs={"server_default": "0"})
    purpose: str = Field(default="", sa_column_kwargs={"server_default": ""})
    purpose_creator: str = Field(default="", sa_column_kwargs={"server_default": ""})
    purpose_last_set: int = Field(default=0, sa_column_kwargs={"server_default": "0"})


class Member(SQLModel, table=True):
    channel_id: str = Field(primary_key=True, foreign_key="channel.id")
    user_id: str = Field(primary_key=True, foreign_key="user.id")


class Draft(SQLModel, table=True):
    user_id: str = Field(primary_key=True, foreign_key="user.id")
    channel_id: str = Field(primary_key=True, foreign_key="channel.id")
    thread_ts: str = Field(default="", primary_key=True)
    text: str = ""
    blocks: list[dict[str, Any]] | None = Field(
        default=None, sa_column=Column(JSON(none_as_null=True), nullable=True)
    )
    revision: int = Field(default=0, sa_type=BigInteger)


class ComposeDraft(SQLModel, table=True):
    user_id: str = Field(primary_key=True, foreign_key="user.id")
    id: str = Field(primary_key=True)
    users: list[str] = Field(
        default_factory=list, sa_column=Column(JSON, nullable=False)
    )
    channel: str = ""
    name: str = ""
    expected_name: str = ""
    text: str = ""
    blocks: list[dict[str, Any]] | None = Field(
        default=None, sa_column=Column(JSON(none_as_null=True), nullable=True)
    )
    revision: int = Field(default=0, sa_type=BigInteger)
    deleted: bool = False
    scheduled_id: str | None = None
    scheduled_revision: int | None = Field(default=None, sa_type=BigInteger)
    thread_ts: str = Field(default="", sa_column_kwargs={"server_default": ""})


class ScheduledMessage(SQLModel, table=True):
    id: str = Field(primary_key=True)
    scheduled_message_id: str = Field(unique=True, index=True)
    user_id: str = Field(foreign_key="user.id")
    channel_id: str = Field(foreign_key="channel.id", index=True)
    thread_ts: int | None = Field(default=None, sa_type=BigInteger)
    text: str
    blocks: list[dict[str, Any]] | None = Field(
        default=None, sa_column=Column(JSON(none_as_null=True), nullable=True)
    )
    author_text: str | None = None
    post_at: int = Field(sa_type=BigInteger, index=True)
    date_created: int = Field(sa_type=BigInteger)
    origin: str
    token_fingerprint: str | None = None
    revision: int = Field(default=0, sa_type=BigInteger)
    status: str = Field(default="pending", index=True)
    posted_ts: int | None = Field(default=None, sa_type=BigInteger)
    error: str | None = None


class Message(SQLModel, table=True):
    __table_args__ = (
        ForeignKeyConstraint(
            ["channel_id", "thread_ts"], ["message.channel_id", "message.ts"]
        ),
    )

    channel_id: str = Field(primary_key=True, foreign_key="channel.id")
    ts: int = Field(primary_key=True, sa_type=BigInteger)
    user_id: str = Field(foreign_key="user.id")
    text: str
    blocks: list[dict[str, Any]] | None = Field(
        default=None, sa_column=Column(JSON(none_as_null=True), nullable=True)
    )
    thread_ts: int | None = Field(default=None, sa_type=BigInteger)
    edited_ts: int | None = Field(default=None, sa_type=BigInteger)
    subtype: str | None = None
    old_value: str | None = None
    new_value: str | None = None
    deleted: bool = Field(default=False, sa_column_kwargs={"server_default": "false"})


class Emoji(SQLModel, table=True):
    name: str = Field(primary_key=True)


class Reaction(SQLModel, table=True):
    __table_args__ = (
        ForeignKeyConstraint(
            ["channel_id", "message_ts"], ["message.channel_id", "message.ts"]
        ),
        UniqueConstraint(
            "channel_id",
            "message_ts",
            "name",
            "user_id",
            name="reaction_message_name_user_key",
        ),
    )

    id: int | None = Field(default=None, primary_key=True)
    channel_id: str
    message_ts: int = Field(sa_type=BigInteger)
    name: str
    user_id: str = Field(foreign_key="user.id")


class WorldMeta(SQLModel, table=True):
    __tablename__ = "world_meta"  # pyright: ignore[reportAssignmentType]

    key: str = Field(primary_key=True)
    value: str
