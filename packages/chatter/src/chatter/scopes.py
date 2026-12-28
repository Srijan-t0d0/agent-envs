"""The OAuth scope each Web API method needs."""

from sqlmodel.ext.asyncio.session import AsyncSession

from chatter.wire import ApiError

# The one scope each public method needs; None means any valid token.
METHOD_SCOPES: dict[str, str | None] = {
    "auth.test": None,
    "bots.info": "users:read",
    "team.info": "team:read",
    "emoji.list": "emoji:read",
    "users.list": "users:read",
    "users.info": "users:read",
    "users.getPresence": "users:read",
    "users.setPresence": "users:write",
    "users.lookupByEmail": "users:read.email",
    "users.conversations": "channels:read",
    "users.profile.get": "users.profile:read",
    "users.profile.set": "users.profile:write",
    "dnd.info": "dnd:read",
    "dnd.setSnooze": "dnd:write",
    "dnd.endSnooze": "dnd:write",
    "conversations.list": "channels:read",
    "conversations.info": "channels:read",
    "conversations.members": "channels:read",
    "conversations.history": "channels:history",
    "conversations.replies": "channels:history",
    "conversations.mark": "channels:write",
    "conversations.open": "im:write",
    "conversations.join": "channels:join",
    "conversations.create": "channels:manage",
    "conversations.leave": "channels:manage",
    "conversations.invite": "channels:manage",
    "conversations.kick": "channels:manage",
    "conversations.rename": "channels:manage",
    "conversations.setTopic": "channels:manage",
    "conversations.setPurpose": "channels:manage",
    "conversations.archive": "channels:manage",
    "conversations.unarchive": "channels:manage",
    "chat.postMessage": "chat:write",
    "chat.postEphemeral": "chat:write",
    "chat.update": "chat:write",
    "chat.delete": "chat:write",
    "chat.getPermalink": None,
    "chat.scheduleMessage": "chat:write",
    "chat.scheduledMessages.list": "chat:write",
    "chat.deleteScheduledMessage": "chat:write",
    "reactions.add": "reactions:write",
    "reactions.remove": "reactions:write",
    "reactions.get": "reactions:read",
    "reactions.list": "reactions:read",
    "files.upload": "files:write",
    "files.getUploadURLExternal": "files:write",
    "files.completeUploadExternal": "files:write",
    "files.delete": "files:write",
    "files.info": "files:read",
    "files.list": "files:read",
    "search.all": "search:read",
    "search.files": "search:read",
    "search.messages": "search:read",
    "stars.add": "stars:write",
    "stars.remove": "stars:write",
    "stars.list": "stars:read",
    "pins.add": "pins:write",
    "pins.remove": "pins:write",
    "pins.list": "pins:read",
    "reminders.add": "reminders:write",
    "reminders.complete": "reminders:write",
    "reminders.delete": "reminders:write",
    "reminders.list": "reminders:read",
    "reminders.info": "reminders:read",
}
USER_SCOPES = sorted({scope for scope in METHOD_SCOPES.values() if scope})


def granted_scopes(stored: str | None) -> list[str]:
    return USER_SCOPES if stored is None else [s for s in stored.split(",") if s]


def check_scope(method: str, scopes: list[str]) -> None:
    needed = METHOD_SCOPES.get(method)
    if needed is not None and needed not in scopes:
        raise ApiError("missing_scope", needed=needed, provided=",".join(scopes))


def can_see_email(session: AsyncSession) -> bool:
    return "users:read.email" in session.info.get("scopes", USER_SCOPES)
