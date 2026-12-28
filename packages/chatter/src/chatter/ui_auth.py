"""Bearer authentication and JSON bodies for the private routes.

These are plain calls rather than FastAPI dependencies: FastAPI resolves
dependencies before it reports an invalid body model, so moving the check into
one would answer 401 where a route now answers 422.
"""

from typing import Any

from fastapi import HTTPException, Request
from sqlmodel.ext.asyncio.session import AsyncSession

from chatter.models import Token, User
from chatter.wire import ApiError


def bearer_token(request: Request) -> str | None:
    header = request.headers.get("authorization", "")
    token = header.removeprefix("Bearer ") if header.startswith("Bearer ") else ""
    # PostgreSQL text cannot hold NUL, so no stored token can match one.
    return token if token and "\0" not in token else None


def unauthorized() -> HTTPException:
    return HTTPException(status_code=401, detail="Unauthorized")


async def find_user(request: Request, session: AsyncSession) -> User | None:
    token = bearer_token(request)
    if token is None:
        return None
    credential = await session.get(Token, token)
    user = await session.get(User, credential.user_id) if credential else None
    return None if user is None or user.deleted else user


async def current_user(request: Request, session: AsyncSession) -> User:
    user = await find_user(request, session)
    if user is None:
        raise unauthorized()
    return user


async def json_body(request: Request) -> dict[str, Any]:
    try:
        body = await request.json()
    except ValueError:
        raise ApiError("invalid_arguments") from None
    if not isinstance(body, dict):
        raise ApiError("invalid_arguments")
    return body
