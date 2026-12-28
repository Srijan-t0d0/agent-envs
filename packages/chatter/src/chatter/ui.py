"""Assemble the private UI routes beside the public Web API."""

from fastapi import FastAPI, Request
from pydantic import BaseModel
from sqlalchemy import func
from sqlmodel import col, select

from chatter import (
    channel_management,
    channel_prefs,
    compose_drafts,
    drafts,
    forward_ui,
    group_names,
    identity,
    messages,
    saved,
    scheduled_ui,
    sidebar,
    threads,
    unreads,
)
from chatter.api import create_app
from chatter.clock import world_seconds
from chatter.models import Emoji, Member, Message, User
from chatter.ui_auth import current_user


class PublicUser(BaseModel):
    id: str
    name: str
    real_name: str
    display_name: str
    is_bot: bool
    deleted: bool
    # Public identity: email/phone stay out of this projection.
    title: str = ""
    pronouns: str = ""
    status_text: str = ""
    status_emoji: str = ""
    status_expiration: int = 0
    presence: str = "auto"
    dnd_snooze_until: int = 0


class Bootstrap(BaseModel):
    world_time: int
    current_user_id: str
    preferences: dict[str, str | bool | list[str]]
    users: list[PublicUser]
    emoji_names: list[str]
    recent_channels: list[str]
    # Per-user conversation stars and notification prefs (sidebar).
    starred_channels: list[str] = []
    muted_channels: list[str] = []
    channel_notifications: dict[str, str] = {}


def create_ui_app(url: str) -> FastAPI:
    app = create_app(url)

    saved.register_ui_routes(app)
    identity.register_ui_routes(app)
    channel_prefs.register_ui_routes(app)
    channel_management.register_channel_admin_routes(app)
    sidebar.register_ui_routes(app)
    threads.register_ui_routes(app)
    unreads.register_ui_routes(app)
    scheduled_ui.register_ui_routes(app)
    compose_drafts.register_ui_routes(app)
    drafts.register_ui_routes(app)

    @app.get("/ui/bootstrap")
    async def bootstrap(request: Request) -> Bootstrap:
        async with app.state.sessions() as session:
            user = await current_user(request, session)
            users = (await session.exec(select(User))).all()
            now = await world_seconds(session)
            return Bootstrap(
                world_time=now,
                current_user_id=user.id,
                preferences=identity.preferences_of(user),
                recent_channels=list(
                    (
                        await session.exec(
                            select(Message.channel_id)
                            .join(
                                Member,
                                col(Member.channel_id) == col(Message.channel_id),
                            )
                            .where(Member.user_id == user.id)
                            .group_by(Message.channel_id)
                            .order_by(func.max(Message.ts).desc())
                        )
                    ).all()
                ),
                # Code-point order: database collation would interleave "+1::…".
                emoji_names=sorted((await session.exec(select(Emoji.name))).all()),
                users=[
                    PublicUser.model_validate(item, from_attributes=True)
                    for item in users
                ],
                **await channel_prefs.sidebar_prefs(session, user),
            )

    forward_ui.register_ui_routes(app)
    messages.register_ui_routes(app)
    unreads.register_unread_routes(app)
    group_names.register_ui_routes(app)
    channel_management.register_replace_route(app)

    return app
