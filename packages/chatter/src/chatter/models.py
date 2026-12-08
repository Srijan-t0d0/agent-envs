"""SQLModel tables for the persisted workspace."""

from typing import Any, TypedDict

from sqlalchemy import (
    JSON,
    BigInteger,
    Column,
    ForeignKeyConstraint,
    LargeBinary,
    UniqueConstraint,
)
from sqlmodel import Field, SQLModel


class ForwardSnapshot(TypedDict):
    channel: str
    ts: str
    thread_ts: str | None
    user: str
    author_name: str
    text: str
    blocks: list[dict[str, Any]] | None
    kind: str
    label: str
    permalink: str
    is_private: bool


class MessageLink(TypedDict):
    source_channel: str
    source_ts: str
    source_thread_ts: str | None
    permalink: str
    label: str
    preview: ForwardSnapshot | None
    preview_enabled: bool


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
    # V7: Unix seconds when the status clears on the world clock; 0 = never.
    status_expiration: int = Field(
        default=0, sa_type=BigInteger, sa_column_kwargs={"server_default": "0"}
    )
    pronouns: str = Field(default="", sa_column_kwargs={"server_default": ""})
    # Batch 7: own-profile panel fields (start_date is YYYY-MM-DD or "").
    name_pronunciation: str = Field(default="", sa_column_kwargs={"server_default": ""})
    about_me: str = Field(default="", sa_column_kwargs={"server_default": ""})
    start_date: str = Field(default="", sa_column_kwargs={"server_default": ""})
    # Batch 7: who invited this pending (is_invited_user) member, and when.
    invited_by: str = Field(default="", sa_column_kwargs={"server_default": ""})
    invited_at: int = Field(
        default=0, sa_type=BigInteger, sa_column_kwargs={"server_default": "0"}
    )
    # "auto" (active) or "away" (manual away), as set by users.setPresence.
    presence: str = Field(default="auto", sa_column_kwargs={"server_default": "auto"})
    # Unix seconds when a DND snooze ends on the world clock; 0 = not snoozed.
    dnd_snooze_until: int = Field(
        default=0, sa_type=BigInteger, sa_column_kwargs={"server_default": "0"}
    )
    # Private per-user UI preferences; never projected to other users.
    preferences: dict[str, Any] = Field(
        default_factory=dict,
        sa_column=Column(JSON, nullable=False, server_default="{}"),
    )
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
    # Comma-separated granted OAuth scopes; None means every user scope.
    scopes: str | None = None


class Bot(SQLModel, table=True):
    """An installed app's bot identity, backed by an is_bot user."""

    id: str = Field(primary_key=True)
    app_id: str
    user_id: str = Field(foreign_key="user.id", unique=True)
    name: str
    updated: int = Field(default=0, sa_type=BigInteger)
    deleted: bool = False


class Ephemeral(SQLModel, table=True):
    """A chat.postEphemeral message, visible only to its target in the UI."""

    id: int | None = Field(default=None, primary_key=True)
    channel_id: str = Field(foreign_key="channel.id", index=True)
    ts: int = Field(sa_type=BigInteger)
    thread_ts: int | None = Field(default=None, sa_type=BigInteger)
    author_id: str = Field(foreign_key="user.id")
    user_id: str = Field(foreign_key="user.id")
    text: str
    blocks: list[dict[str, Any]] | None = Field(
        default=None, sa_column=Column(JSON(none_as_null=True), nullable=True)
    )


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
    # World-clock microseconds of the last content save; 0 for legacy rows.
    updated_us: int = Field(
        default=0, sa_type=BigInteger, sa_column_kwargs={"server_default": "0"}
    )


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
    message_link: MessageLink | None = Field(
        default=None, sa_column=Column(JSON(none_as_null=True), nullable=True)
    )
    # World-clock microseconds of the last content save; 0 for legacy rows.
    updated_us: int = Field(
        default=0, sa_type=BigInteger, sa_column_kwargs={"server_default": "0"}
    )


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
    message_link: MessageLink | None = Field(
        default=None, sa_column=Column(JSON(none_as_null=True), nullable=True)
    )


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
    forward_snapshot: dict[str, Any] | None = Field(
        default=None, sa_column=Column(JSON(none_as_null=True), nullable=True)
    )
    message_link: MessageLink | None = Field(
        default=None, sa_column=Column(JSON(none_as_null=True), nullable=True)
    )
    thread_ts: int | None = Field(default=None, sa_type=BigInteger)
    edited_ts: int | None = Field(default=None, sa_type=BigInteger)
    subtype: str | None = None
    old_value: str | None = None
    new_value: str | None = None
    deleted: bool = Field(default=False, sa_column_kwargs={"server_default": "false"})
    # Parity batch 3 (F5): a thread reply also sent to the channel
    # (chat.postMessage reply_broadcast; Slack subtype "thread_broadcast").
    broadcast: bool = Field(default=False, sa_column_kwargs={"server_default": "false"})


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


class ReadMarker(SQLModel, table=True):
    """Per-user read boundary; thread_ts 0 is the conversation itself."""

    __tablename__ = "read_marker"  # pyright: ignore[reportAssignmentType]

    user_id: str = Field(primary_key=True, foreign_key="user.id")
    channel_id: str = Field(primary_key=True, foreign_key="channel.id")
    thread_ts: int = Field(default=0, primary_key=True, sa_type=BigInteger)
    last_read: int = Field(default=0, sa_type=BigInteger)


class File(SQLModel, table=True):
    """Uploaded file metadata; pending until shared into one message."""

    id: str = Field(primary_key=True)
    user_id: str = Field(foreign_key="user.id", index=True)
    # Strictly increasing world-clock microseconds, so newest-first is stable.
    created_us: int = Field(sa_type=BigInteger, index=True)
    name: str
    title: str
    mimetype: str
    filetype: str
    size: int = Field(default=0, sa_type=BigInteger)
    # Set only by an external upload URL until its bytes arrive.
    upload_token: str | None = Field(default=None, unique=True)
    uploaded: bool = False
    channel_id: str | None = Field(default=None, foreign_key="channel.id", index=True)
    message_ts: int | None = Field(default=None, sa_type=BigInteger)
    thread_ts: int | None = Field(default=None, sa_type=BigInteger)
    deleted: bool = False


class FileContent(SQLModel, table=True):
    __tablename__ = "file_content"  # pyright: ignore[reportAssignmentType]

    file_id: str = Field(primary_key=True, foreign_key="file.id")
    data: bytes = Field(sa_column=Column(LargeBinary, nullable=False))


class SavedItem(SQLModel, table=True):
    """A personal "Save for later" entry (legacy star) for one message."""

    __tablename__ = "saved_item"  # pyright: ignore[reportAssignmentType]

    user_id: str = Field(primary_key=True, foreign_key="user.id")
    channel_id: str = Field(primary_key=True, foreign_key="channel.id")
    ts: int = Field(primary_key=True, sa_type=BigInteger)
    created_us: int = Field(sa_type=BigInteger, index=True)
    completed_us: int | None = Field(default=None, sa_type=BigInteger)
    # Batch 6: True for "Add to-do" items (To-dos view), False for "Add to saved".
    todo: bool = Field(default=False, sa_column_kwargs={"server_default": "false"})


class TodoNote(SQLModel, table=True):
    """B4 (AT1): a free-text to-do from To-dos › Add To-do (no message)."""

    __tablename__ = "todo_note"  # pyright: ignore[reportAssignmentType]

    id: str = Field(primary_key=True)
    user_id: str = Field(foreign_key="user.id", index=True)
    text: str
    created_us: int = Field(sa_type=BigInteger)
    completed_us: int | None = Field(default=None, sa_type=BigInteger)
    # The Reminder set from the dialog's "Add reminder", if any.
    reminder_id: str | None = None


class ActivityMark(SQLModel, table=True):
    """Batch 6: per-user Activity read overrides and the reactions watermark."""

    __tablename__ = "activity_mark"  # pyright: ignore[reportAssignmentType]

    user_id: str = Field(primary_key=True, foreign_key="user.id")
    item: str = Field(primary_key=True)
    value: int = Field(default=0, sa_type=BigInteger)


class Pin(SQLModel, table=True):
    """A message pinned to its conversation; shared by all members."""

    channel_id: str = Field(primary_key=True, foreign_key="channel.id")
    ts: int = Field(primary_key=True, sa_type=BigInteger)
    user_id: str = Field(foreign_key="user.id")
    created_us: int = Field(sa_type=BigInteger)


class Reminder(SQLModel, table=True):
    """A one-time personal reminder delivered by Slackbot on the world clock."""

    id: str = Field(primary_key=True)
    user_id: str = Field(foreign_key="user.id", index=True)
    creator: str = Field(foreign_key="user.id")
    text: str
    time: int = Field(sa_type=BigInteger, index=True)
    complete_ts: int = Field(default=0, sa_type=BigInteger)
    fired: bool = False
    deleted: bool = False
    channel_id: str | None = Field(default=None, foreign_key="channel.id")
    message_ts: int | None = Field(default=None, sa_type=BigInteger)
    created_us: int = Field(default=0, sa_type=BigInteger)


class ClosedConversation(SQLModel, table=True):
    """A DM the user closed in the sidebar; newer messages reopen it."""

    __tablename__ = "closed_conversation"  # pyright: ignore[reportAssignmentType]

    user_id: str = Field(primary_key=True, foreign_key="user.id")
    channel_id: str = Field(primary_key=True, foreign_key="channel.id")
    # Latest message ts (microseconds) in the conversation when it was closed.
    closed_us: int = Field(default=0, sa_type=BigInteger)


class ChannelPref(SQLModel, table=True):
    """Per-user conversation preferences: star and notification level.

    Mirrors Slack's starred channels and users.prefs per-channel notification
    settings (``all_notifications_prefs`` / ``muted_channels``)."""

    __tablename__ = "channel_pref"  # pyright: ignore[reportAssignmentType]

    user_id: str = Field(primary_key=True, foreign_key="user.id")
    channel_id: str = Field(primary_key=True, foreign_key="channel.id")
    # World time the conversation was starred; None when not starred.
    starred_us: int | None = Field(default=None, sa_type=BigInteger)
    # "default" follows the user's global preference; else all/mentions/nothing.
    notifications: str = "default"
    muted: bool = False
    # B1 (CH4): "Temporarily mute…" end (world µs) and Advanced settings flags.
    muted_until_us: int | None = Field(default=None, sa_type=BigInteger)
    desktop: bool = True
    mobile: bool = True
    badge_all: bool = False
    follow_threads: bool = False


class ThreadSubscription(SQLModel, table=True):
    """Parity batch 3 (D7/F1): an explicit per-user thread follow state.

    Without a row, a user follows a thread they started, replied in or were
    mentioned in. A row overrides that ("Turn off notifications for replies")."""

    __tablename__ = "thread_subscription"  # pyright: ignore[reportAssignmentType]

    user_id: str = Field(primary_key=True, foreign_key="user.id")
    channel_id: str = Field(primary_key=True, foreign_key="channel.id")
    thread_ts: int = Field(primary_key=True, sa_type=BigInteger)
    following: bool = True
