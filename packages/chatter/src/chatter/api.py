"""Slack-shaped HTTP dispatch and authentication."""

import hashlib
import json
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession
from starlette.exceptions import HTTPException

from chatter.apps import METHODS as APP_METHODS
from chatter.arguments import validate_text
from chatter.channel_management import (
    conversations_archive,
    conversations_create,
    conversations_invite,
    conversations_join,
    conversations_leave,
    conversations_rename,
    conversations_set_purpose,
    conversations_set_topic,
    conversations_unarchive,
)
from chatter.conversations import (
    conversations_info,
    conversations_list,
    conversations_members,
    conversations_open,
)
from chatter.files import METHODS as FILE_METHODS
from chatter.files import UploadedPart, register_routes
from chatter.identity import METHODS as IDENTITY_METHODS
from chatter.messages import (
    chat_delete,
    chat_post_message,
    chat_update,
    conversations_history,
    conversations_replies,
)
from chatter.models import Bot, Token, User, WorldMeta
from chatter.reactions import reactions_add, reactions_remove
from chatter.saved import METHODS as SAVED_METHODS
from chatter.scheduling import delete_scheduled, list_scheduled, schedule_message
from chatter.scopes import check_scope, granted_scopes
from chatter.search import METHODS as SEARCH_METHODS
from chatter.unreads import conversations_mark
from chatter.users import users_info, users_list
from chatter.wire import ApiError

__all__ = [
    "METHODS",
    "Handler",
    "User",
    "auth_test",
    "create_app",
    "read_call",
]

Handler = Callable[[AsyncSession, User, dict[str, Any]], Awaitable[dict[str, Any]]]


async def auth_test(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    metadata = {
        key: await session.get(WorldMeta, key) for key in ("team", "team_id", "url")
    }
    assert all(value is not None for value in metadata.values())
    result: dict[str, Any] = {
        key: value.value for key, value in metadata.items() if value is not None
    } | {
        "user": user.name,
        "user_id": user.id,
    }
    if user.is_bot:
        bot = (await session.exec(select(Bot).where(Bot.user_id == user.id))).first()
        if bot is not None:
            result.update(bot_id=bot.id, app_id=bot.app_id, is_enterprise_install=False)
    return result


METHODS: dict[str, Handler] = {
    "auth.test": auth_test,
    "users.list": users_list,
    "users.info": users_info,
    "conversations.create": conversations_create,
    "conversations.join": conversations_join,
    "conversations.leave": conversations_leave,
    "conversations.invite": conversations_invite,
    "conversations.rename": conversations_rename,
    "conversations.setTopic": conversations_set_topic,
    "conversations.setPurpose": conversations_set_purpose,
    "conversations.archive": conversations_archive,
    "conversations.unarchive": conversations_unarchive,
    "conversations.list": conversations_list,
    "conversations.info": conversations_info,
    "conversations.members": conversations_members,
    "conversations.open": conversations_open,
    "conversations.history": conversations_history,
    "conversations.mark": conversations_mark,
    "chat.postMessage": chat_post_message,
    "chat.scheduleMessage": schedule_message,
    "chat.scheduledMessages.list": list_scheduled,
    "chat.deleteScheduledMessage": delete_scheduled,
    "chat.update": chat_update,
    "chat.delete": chat_delete,
    "conversations.replies": conversations_replies,
    "reactions.add": reactions_add,
    "reactions.remove": reactions_remove,
    **FILE_METHODS,
    **SEARCH_METHODS,
    **SAVED_METHODS,
    **IDENTITY_METHODS,
    **APP_METHODS,
}


async def read_call(
    request: Request,
) -> tuple[dict[str, Any], str | None, ApiError | None]:
    # Read form tokens now, but defer body errors so authentication wins.
    args: dict[str, Any] = dict(request.query_params)
    token = args.pop("token", None)
    body_error = None
    content_type = request.headers.get("content-type", "").split(";")[0].strip()
    if content_type == "application/json":
        try:
            body = json.loads(await request.body() or b"{}")
            if isinstance(body, dict):
                # JSON tokens must neither authenticate nor reach the handler.
                body.pop("token", None)
                args.update(body)
            else:
                body_error = ApiError("json_not_object")
        except ValueError:
            body_error = ApiError("invalid_json")
    elif content_type in ("application/x-www-form-urlencoded", "multipart/form-data"):
        try:
            form = await request.form()
            # Multipart fields can be UploadFiles; handlers only receive text,
            # except one "file" part as UploadedPart (JSON cannot forge it).
            fields: dict[str, Any] = {
                key: value for key, value in form.items() if isinstance(value, str)
            }
            part = form.get("file")
            if part is not None and not isinstance(part, str):
                fields["file"] = UploadedPart(
                    filename=part.filename or "",
                    content_type=part.content_type or "",
                    data=await part.read(),
                )
            token = fields.pop("token", token)
            args.update(fields)
        except HTTPException:
            body_error = ApiError("invalid_form_data")
    # Applying credentials last gives header > form > query precedence.
    header = request.headers.get("authorization", "")
    if header.startswith("Bearer "):
        token = header.removeprefix("Bearer ")
    return args, token, body_error


def create_app(url: str) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        engine = create_async_engine(url, pool_size=2, max_overflow=3)
        app.state.sessions = async_sessionmaker(
            engine, class_=AsyncSession, expire_on_commit=False
        )
        try:
            yield
        finally:
            await engine.dispose()

    app = FastAPI(lifespan=lifespan)

    @app.api_route("/api/{method}", methods=["GET", "POST"])
    async def call(method: str, request: Request) -> dict[str, Any]:
        try:
            if method not in METHODS:
                raise ApiError("unknown_method", req_method=method)
            args, token, body_error = await read_call(request)
            if token is None:
                raise ApiError("not_authed")
            validate_text(token, "invalid_auth")
            async with app.state.sessions() as session:
                credential = await session.get(Token, token)
                user = (
                    await session.get(User, credential.user_id)
                    if credential is not None
                    else None
                )
                if user is None:
                    raise ApiError("invalid_auth")
                if user.deleted:
                    raise ApiError("account_inactive")
                scopes = granted_scopes(credential.scopes if credential else None)
                check_scope(method, scopes)
                session.info["scopes"] = scopes
                session.info["base_url"] = str(request.base_url).rstrip("/")
                session.info["scheduling_token_fingerprint"] = hashlib.sha256(
                    token.encode("utf-8")
                ).hexdigest()
                if body_error is not None:
                    raise body_error
                # Resolve at request time so late registrations also work.
                return {"ok": True, **await METHODS[method](session, user, args)}
        except ApiError as error:
            return {"ok": False, "error": error.code, **error.fields}

    register_routes(app)
    return app
