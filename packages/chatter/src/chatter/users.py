"""Bounded user directory projections and cursor-paged reads."""

import base64
import binascii
import re
import unicodedata
from typing import Any

from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from chatter.arguments import include_locale, page_cursor, page_limit, validate_text
from chatter.models import User, WorldMeta
from chatter.wire import ApiError


def normalized_name(value: str) -> str:
    return "".join(
        char
        for char in value
        if not char.isalpha() or "LATIN" in unicodedata.name(char, "")
    )


def user_object(user: User, team_id: str, with_locale: bool = False) -> dict[str, Any]:
    result = {
        "id": user.id,
        "team_id": team_id,
        "name": user.name,
        "tz": user.tz,
        "tz_label": user.tz_label,
        "tz_offset": user.tz_offset,
        "is_admin": user.is_admin,
        "is_owner": user.is_owner,
        "is_primary_owner": user.is_primary_owner,
        "is_restricted": user.is_restricted,
        "is_ultra_restricted": user.is_ultra_restricted,
        "is_app_user": user.is_app_user,
        "real_name": user.real_name,
        "is_bot": user.is_bot,
        "deleted": user.deleted,
        "profile": {
            "real_name": user.real_name,
            "real_name_normalized": normalized_name(user.real_name),
            "display_name": user.display_name,
            "display_name_normalized": normalized_name(user.display_name),
            "team": team_id,
            "title": user.title,
            "phone": user.phone,
            "email": user.email,
            "status_text": user.status_text,
            "status_emoji": user.status_emoji,
            "status_expiration": user.status_expiration,
            "pronouns": user.pronouns,
            "name_pronunciation": user.name_pronunciation,
            "about_me": user.about_me,
            "start_date": user.start_date,
        },
    }
    if user.is_invited_user:
        result["is_invited_user"] = True
        result["invited_by"] = user.invited_by
        result["invited_at"] = user.invited_at
    if with_locale:
        result["locale"] = user.locale
    return result


def private_email(session: AsyncSession, item: dict[str, Any]) -> dict[str, Any]:
    """Emails are disclosed only to tokens holding users:read.email."""
    from chatter.apps import can_see_email

    if not can_see_email(session):
        item["profile"].pop("email", None)
    return item


async def users_info(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    user_id = args.get("user", user.id)
    if not isinstance(user_id, str):
        raise ApiError("invalid_arguments")
    validate_text(user_id, "invalid_arguments")
    target = await session.get(User, user_id)
    if target is None:
        raise ApiError("user_not_found")
    team = await session.get(WorldMeta, "team_id")
    assert team is not None
    return {
        "user": private_email(
            session, user_object(target, team.value, include_locale(args))
        )
    }


async def users_list(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    with_locale = include_locale(args)
    limit = page_limit(args)
    cursor = page_cursor(args)
    query = select(User)
    if cursor:
        try:
            if re.fullmatch(r"[A-Za-z0-9_-]+={0,2}", cursor) is None:
                raise ValueError("Invalid base64")
            decoded = base64.b64decode(cursor, altchars=b"-_", validate=True).decode()
            kind, user_id = decoded.split(":", 1)
            if kind != "user" or not user_id:
                raise ValueError("Invalid user cursor")
            validate_text(user_id, "invalid_cursor")
        except (ValueError, binascii.Error) as exc:
            raise ApiError("invalid_cursor") from exc
        if await session.get(User, user_id) is None:
            raise ApiError("invalid_cursor")
        query = query.where(User.id >= user_id)
    rows = list((await session.exec(query.order_by(User.id).limit(limit + 1))).all())
    next_cursor = (
        base64.urlsafe_b64encode(f"user:{rows[limit].id}".encode()).decode("ascii")
        if len(rows) > limit
        else ""
    )
    team = await session.get(WorldMeta, "team_id")
    assert team is not None
    return {
        "members": [
            private_email(session, user_object(row, team.value, with_locale))
            for row in rows[:limit]
        ],
        "response_metadata": {"next_cursor": next_cursor},
    }
