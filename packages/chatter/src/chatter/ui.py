"""Read-only workspace display data alongside the existing Chatter API."""

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel
from sqlmodel import select

from chatter.api import create_app
from chatter.models import Emoji, Token, User


class PublicUser(BaseModel):
    id: str
    name: str
    real_name: str
    is_bot: bool
    deleted: bool


class Bootstrap(BaseModel):
    current_user_id: str
    users: list[PublicUser]
    emoji_names: list[str]


def create_ui_app(url: str) -> FastAPI:
    app = create_app(url)

    @app.get("/ui/bootstrap")
    async def bootstrap(request: Request) -> Bootstrap:
        header = request.headers.get("authorization", "")
        token = header.removeprefix("Bearer ") if header.startswith("Bearer ") else ""
        if not token or "\0" in token:
            raise HTTPException(status_code=401, detail="Unauthorized")
        async with app.state.sessions() as session:
            credential = await session.get(Token, token)
            user = (
                await session.get(User, credential.user_id)
                if credential is not None
                else None
            )
            if user is None:
                raise HTTPException(status_code=401, detail="Unauthorized")
            users = (await session.exec(select(User))).all()
            return Bootstrap(
                current_user_id=user.id,
                emoji_names=list(
                    (await session.exec(select(Emoji.name).order_by(Emoji.name))).all()
                ),
                users=[
                    PublicUser.model_validate(item, from_attributes=True)
                    for item in users
                ],
            )

    return app
