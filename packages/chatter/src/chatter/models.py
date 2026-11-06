"""SQLModel tables for the persisted workspace."""

from sqlalchemy import BigInteger, ForeignKeyConstraint, UniqueConstraint
from sqlmodel import Field, SQLModel


class User(SQLModel, table=True):
    id: str = Field(primary_key=True)
    name: str
    real_name: str
    is_bot: bool = False
    deleted: bool = False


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


class Member(SQLModel, table=True):
    channel_id: str = Field(primary_key=True, foreign_key="channel.id")
    user_id: str = Field(primary_key=True, foreign_key="user.id")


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
    thread_ts: int | None = Field(default=None, sa_type=BigInteger)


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
