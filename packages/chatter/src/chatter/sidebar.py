"""Private sidebar state: closing and reopening direct messages (Slack's
"Close conversation"). A closed DM stays hidden until a newer message arrives
or the user opens it again."""

from typing import Any

from fastapi import FastAPI, HTTPException, Request
from sqlalchemy import func
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from chatter.conversations import require_channel
from chatter.models import ClosedConversation, Message, Token, User
from chatter.wire import ApiError


async def closed_conversations(session: AsyncSession, user: User) -> list[str]:
    rows = (
        await session.exec(
            select(ClosedConversation).where(ClosedConversation.user_id == user.id)
        )
    ).all()
    hidden: list[str] = []
    for row in rows:
        latest = (
            await session.exec(
                select(func.max(Message.ts)).where(
                    Message.channel_id == row.channel_id,
                    col(Message.thread_ts).is_(None),
                    ~col(Message.deleted),
                )
            )
        ).first()
        if (latest or 0) <= row.closed_us:
            hidden.append(row.channel_id)
    return sorted(hidden)


async def set_closed(session: AsyncSession, user: User, args: dict[str, Any]) -> None:
    channel = await require_channel(session, user, args, "channel_not_found")
    closed = args.get("closed", True)
    if not isinstance(closed, bool):
        raise ApiError("invalid_arguments")
    if channel.kind == "channel":
        raise ApiError("method_not_supported_for_channel_type")
    row = await session.get(ClosedConversation, (user.id, channel.id))
    if closed:
        latest = (
            await session.exec(
                select(func.max(Message.ts)).where(Message.channel_id == channel.id)
            )
        ).first()
        if row is None:
            row = ClosedConversation(user_id=user.id, channel_id=channel.id)
        row.closed_us = latest or 0
        session.add(row)
    elif row is not None:
        await session.delete(row)
    await session.commit()


def register_ui_routes(app: FastAPI) -> None:
    @app.get("/ui/sidebar")
    @app.post("/ui/sidebar")
    async def sidebar(request: Request) -> dict[str, object]:
        header = request.headers.get("authorization", "")
        token = header.removeprefix("Bearer ") if header.startswith("Bearer ") else ""
        if not token or "\0" in token:
            raise HTTPException(status_code=401, detail="Unauthorized")
        async with app.state.sessions() as session:
            credential = await session.get(Token, token)
            user = await session.get(User, credential.user_id) if credential else None
            if user is None or user.deleted:
                raise HTTPException(status_code=401, detail="Unauthorized")
            try:
                if request.method == "POST":
                    try:
                        body = await request.json()
                    except ValueError:
                        raise ApiError("invalid_arguments") from None
                    if not isinstance(body, dict):
                        raise ApiError("invalid_arguments")
                    await set_closed(session, user, body)
                return {"ok": True, "closed": await closed_conversations(session, user)}
            except ApiError as exc:
                await session.rollback()
                return {"ok": False, "error": exc.code, **exc.fields}
