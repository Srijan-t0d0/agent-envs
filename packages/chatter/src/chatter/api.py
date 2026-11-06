"""Slack-shaped HTTP dispatch and authentication."""

import json
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlmodel.ext.asyncio.session import AsyncSession
from starlette.exceptions import HTTPException

from chatter.arguments import require, validate_text
from chatter.conversations import (
    chat_post_message,
    conversations_history,
    conversations_list,
    conversations_replies,
    reactions_add,
    reactions_remove,
)
from chatter.models import Token, User
from chatter.wire import ApiError

__all__ = [
    "METHODS",
    "Handler",
    "User",
    "auth_test",
    "create_app",
    "read_call",
    "require",
]

Handler = Callable[[AsyncSession, User, dict[str, Any]], Awaitable[dict[str, Any]]]


async def auth_test(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    return {
        "team": "Chatter",
        "team_id": "T0000CHAT",
        "url": "https://chatter.test/",
        "user": user.name,
        "user_id": user.id,
    }


METHODS: dict[str, Handler] = {
    "auth.test": auth_test,
    "conversations.list": conversations_list,
    "conversations.history": conversations_history,
    "chat.postMessage": chat_post_message,
    "conversations.replies": conversations_replies,
    "reactions.add": reactions_add,
    "reactions.remove": reactions_remove,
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
            # Multipart fields can be UploadFiles; handlers only receive text.
            body = {key: value for key, value in form.items() if isinstance(value, str)}
            token = body.pop("token", token)
            args.update(body)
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
                if body_error is not None:
                    raise body_error
                # Resolve at request time so late registrations also work.
                return {"ok": True, **await METHODS[method](session, user, args)}
        except ApiError as error:
            return {"ok": False, "error": error.code, **error.fields}

    return app
