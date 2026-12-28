"""V7 lean: own profile edits, custom status, presence, DND snooze and preferences.

Status and snooze expiry run on the world clock: advance_clock calls
expire_identity, so every projection reads already-cleared rows.
"""

import hashlib
import json
import re
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import FastAPI, HTTPException, Request
from sqlalchemy import func
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from chatter.arguments import validate_text
from chatter.models import Emoji, Token, User, WorldMeta
from chatter.users import user_object
from chatter.wire import ApiError

# Status emoji beyond the workspace reaction set, matching the UI presets.
STATUS_EMOJI = (
    "speech_balloon",
    "calendar",
    "palm_tree",
    "house_with_garden",
    "car",
    "face_with_thermometer",
    "spiral_calendar_pad",
    "headphones",
    "coffee",
)
# Editable profile fields and their maximum lengths.
PROFILE_FIELDS = {
    "real_name": 80,
    "display_name": 80,
    "title": 100,
    "pronouns": 30,
    "phone": 30,
    "status_text": 100,
    "status_emoji": 64,
    "status_expiration": 0,
    "name_pronunciation": 100,
    "about_me": 1000,
    "start_date": 10,
}
HALF_HOURS = tuple(f"{h:02d}:{m:02d}" for h in range(24) for m in (0, 30))
PREFERENCES = {
    "theme": ("dark", "light", "system"),
    "name_display": ("real_name", "display_name"),
    "time_format": ("12h", "24h"),
    # Batch 7 sections: Notifications, Mark as read, Advanced (Enter behaviour).
    "notifications": ("all", "mentions", "nothing"),
    "mark_read": ("where_left", "newest_read", "newest_unread"),
    "enter_behavior": ("send", "newline"),
    # Parity2 B5: Notifications, Availability (working hours), Home, Language, Advanced.
    "reminder_time": HALF_HOURS,
    "work_days": ("every_day", "weekdays"),
    "work_start": HALF_HOURS,
    "work_end": HALF_HOURS,
    "sidebar_filter": ("active", "unreads", "mentions", "all"),
    "language": ("en-US", "en-GB"),
    "search_sort": ("relevant", "last_used"),
}
# On/off preferences and their defaults.
FLAGS = {
    "thread_replies": True,
    "vip_override": True,
    "activity_dms": True,
    "activity_all_posts": False,
    "activity_todos": True,
    "tz_auto": False,
    "cmd_f_search": False,
    "cmd_k_switcher": True,
    # Set by the status dialog's "Pause notifications until status is cleared".
    "status_pause": False,
}
# Home › "Always show in the sidebar:" items.
HOME_ITEMS = ("unreads", "huddles", "threads", "saved", "drafts", "directories")
DEFAULT_HOME = ["huddles", "threads", "saved", "drafts", "directories"]
DEFAULT_PREFERENCES = {
    "theme": "dark",
    "name_display": "real_name",
    "time_format": "12h",
    "notifications": "mentions",
    "mark_read": "where_left",
    "enter_behavior": "send",
    "reminder_time": "09:00",
    "work_days": "weekdays",
    "work_start": "09:00",
    "work_end": "17:00",
    "sidebar_filter": "all",
    "language": "en-US",
    "search_sort": "relevant",
}


def keywords_of(user: User) -> list[str]:
    """Preferences › Notifications › Channel keywords: comma-separated, case-insensitive."""
    raw = (user.preferences or {}).get("keywords")
    if not isinstance(raw, str):
        return []
    return list(dict.fromkeys(k.strip().lower() for k in raw.split(",") if k.strip()))


# Language & region: the time zones a member may choose, with Slack-style labels
# (standard name, daylight name). The offset follows the world clock's date.
TIMEZONES = {
    "UTC": ("Coordinated Universal Time", "Coordinated Universal Time"),
    "America/Los_Angeles": ("Pacific Standard Time", "Pacific Daylight Time"),
    "America/Denver": ("Mountain Standard Time", "Mountain Daylight Time"),
    "America/Chicago": ("Central Standard Time", "Central Daylight Time"),
    "America/New_York": ("Eastern Standard Time", "Eastern Daylight Time"),
    "Europe/London": ("Greenwich Mean Time", "British Summer Time"),
    "Europe/Berlin": ("Central European Time", "Central European Summer Time"),
    "Asia/Kolkata": ("India Standard Time", "India Standard Time"),
    "Asia/Tokyo": ("Japan Standard Time", "Japan Standard Time"),
    "Australia/Sydney": (
        "Australian Eastern Standard Time",
        "Australian Eastern Daylight Time",
    ),
}
EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")


async def now_s(session: AsyncSession) -> int:
    clock = await session.get(WorldMeta, "clock_us")
    assert clock is not None
    return int(clock.value) // 1_000_000


async def expire_identity(session: AsyncSession, clock_us: int) -> None:
    """Clear statuses and DND snoozes whose world-clock expiry has passed."""
    now = clock_us // 1_000_000
    rows = (
        await session.exec(
            select(User).where(
                (
                    (col(User.status_expiration) > 0)
                    & (col(User.status_expiration) <= now)
                )
                | (
                    (col(User.dnd_snooze_until) > 0)
                    & (col(User.dnd_snooze_until) <= now)
                )
            )
        )
    ).all()
    for user in rows:
        if 0 < user.status_expiration <= now:
            user.status_text, user.status_emoji, user.status_expiration = "", "", 0
            end_status_pause(user)
        if 0 < user.dnd_snooze_until <= now:
            user.dnd_snooze_until = 0
        session.add(user)
    await session.flush()


def end_status_pause(user: User) -> None:
    """A pause tied to the status ("until status is cleared") ends with it."""
    if (user.preferences or {}).get("status_pause"):
        user.dnd_snooze_until = 0
        user.preferences = {**(user.preferences or {}), "status_pause": False}


def integer(value: Any, error: str) -> int:
    if isinstance(value, bool):
        raise ApiError(error)
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ApiError(error) from None


async def team_id(session: AsyncSession) -> str:
    team = await session.get(WorldMeta, "team_id")
    assert team is not None
    return team.value


async def target_user(session: AsyncSession, user: User, args: dict[str, Any]) -> User:
    target_id = args.get("user") or user.id
    if not isinstance(target_id, str):
        raise ApiError("invalid_arguments")
    validate_text(target_id, "invalid_arguments")
    target = await session.get(User, target_id)
    if target is None:
        raise ApiError("user_not_found")
    return target


async def users_profile_get(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    target = await target_user(session, user, args)
    return {"profile": user_object(target, await team_id(session))["profile"]}


def parse_profile(args: dict[str, Any]) -> dict[str, Any]:
    raw = args.get("profile")
    if raw is not None:
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except ValueError:
                raise ApiError("invalid_profile") from None
        if not isinstance(raw, dict):
            raise ApiError("invalid_profile")
        changes: dict[str, Any] = dict(raw)
    elif args.get("name"):
        changes = {args["name"]: args.get("value", "")}
    else:
        raise ApiError("invalid_profile")
    if not changes:
        raise ApiError("invalid_profile")
    for key, value in changes.items():
        if key not in PROFILE_FIELDS:
            raise ApiError("invalid_profile", field=key)
        if key == "status_expiration":
            continue
        if not isinstance(value, str):
            raise ApiError("invalid_profile", field=key)
        validate_text(value, "invalid_profile")
    return changes


async def users_profile_set(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    if args.get("user") not in (None, "", user.id):
        # Only workspace admins may edit someone else; this slice grants nobody.
        raise ApiError("not_admin")
    changes = parse_profile(args)
    expiration = None
    for key, value in changes.items():
        if key == "status_expiration":
            expiration = integer(value, "invalid_profile")
            if expiration < 0:
                raise ApiError("invalid_profile", field=key)
            continue
        value = value.strip()
        if len(value) > PROFILE_FIELDS[key]:
            raise ApiError(
                "invalid_name_maxlength" if key.endswith("name") else "too_long",
                field=key,
            )
        if key == "real_name" and not value:
            raise ApiError("invalid_name_required")
        if key == "phone" and value and re.fullmatch(r"[0-9+()\-. ]+", value) is None:
            raise ApiError("invalid_profile", field=key)
        if key == "start_date" and value:
            try:
                date.fromisoformat(value)
            except ValueError:
                raise ApiError("invalid_profile", field=key) from None
        if key == "status_emoji" and value:
            match = re.fullmatch(r":([a-z0-9_+-]+):", value)
            if match is None:
                raise ApiError("profile_status_set_failed_not_emoji_syntax")
            name = match.group(1)
            if name not in STATUS_EMOJI and await session.get(Emoji, name) is None:
                raise ApiError("profile_status_set_failed_not_valid_emoji")
        changes[key] = value
    for key, value in changes.items():
        if key != "status_expiration":
            setattr(user, key, value)
    if expiration is not None:
        user.status_expiration = expiration
    elif "status_text" in changes or "status_emoji" in changes:
        # A status change without an expiry means "Don't clear".
        user.status_expiration = 0
    if user.status_text and not user.status_emoji:
        user.status_emoji = ":speech_balloon:"
    # An expiry already in the past, or an empty status, leaves nothing to show.
    if (
        not user.status_text
        and not user.status_emoji
        or (0 < user.status_expiration <= await now_s(session))
    ):
        user.status_text, user.status_emoji, user.status_expiration = "", "", 0
    if not user.status_text:
        end_status_pause(user)
    session.add(user)
    await session.commit()
    return {"profile": user_object(user, await team_id(session))["profile"]}


def presence_of(user: User) -> str:
    return "away" if user.deleted or user.presence == "away" else "active"


async def users_get_presence(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    target = await target_user(session, user, args)
    result: dict[str, Any] = {"presence": presence_of(target)}
    if target.id == user.id:
        result |= {
            "online": presence_of(target) == "active",
            "auto_away": False,
            "manual_away": target.presence == "away",
            "connection_count": 1,
            "last_activity": await now_s(session),
        }
    return result


async def users_set_presence(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    presence = args.get("presence")
    if not presence:
        raise ApiError("missing_argument")
    if presence not in ("auto", "away"):
        raise ApiError("invalid_presence")
    user.presence = presence
    session.add(user)
    await session.commit()
    return {}


def snooze_fields(user: User, now: int) -> dict[str, Any]:
    active = user.dnd_snooze_until > now
    result: dict[str, Any] = {"snooze_enabled": active}
    if active:
        result |= {
            "snooze_endtime": user.dnd_snooze_until,
            "snooze_remaining": user.dnd_snooze_until - now,
            "snooze_is_indefinite": False,
        }
    return result


# No scheduled DND hours in this slice; only manual snoozes.
NO_SCHEDULE = {"dnd_enabled": False, "next_dnd_start_ts": 1, "next_dnd_end_ts": 1}


async def dnd_info(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    target = await target_user(session, user, args)
    now = await now_s(session)
    if target.id == user.id:
        return NO_SCHEDULE | snooze_fields(target, now)
    return NO_SCHEDULE | {"snooze_enabled": target.dnd_snooze_until > now}


async def dnd_set_snooze(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    minutes = args.get("num_minutes")
    if minutes is None or minutes == "":
        raise ApiError("missing_argument")
    count = integer(minutes, "invalid_arguments")
    if count < 1 or count > 60 * 24 * 366:
        raise ApiError("invalid_arguments")
    now = await now_s(session)
    user.dnd_snooze_until = now + count * 60
    session.add(user)
    await session.commit()
    return snooze_fields(user, now)


async def dnd_end_snooze(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    if user.dnd_snooze_until <= await now_s(session):
        raise ApiError("snooze_not_active")
    user.dnd_snooze_until = 0
    session.add(user)
    await session.commit()
    return NO_SCHEDULE | {"snooze_enabled": False}


METHODS = {
    "users.profile.get": users_profile_get,
    "users.profile.set": users_profile_set,
    "users.getPresence": users_get_presence,
    "users.setPresence": users_set_presence,
    "dnd.info": dnd_info,
    "dnd.setSnooze": dnd_set_snooze,
    "dnd.endSnooze": dnd_end_snooze,
}


def preferences_of(user: User) -> dict[str, Any]:
    stored = user.preferences or {}
    result: dict[str, Any] = {
        key: stored[key] if stored.get(key) in allowed else DEFAULT_PREFERENCES[key]
        for key, allowed in PREFERENCES.items()
    }
    for key, default in FLAGS.items():
        result[key] = stored[key] if isinstance(stored.get(key), bool) else default
    home = stored.get("home_show")
    result["home_show"] = (
        [item for item in HOME_ITEMS if item in home]
        if isinstance(home, list)
        else DEFAULT_HOME
    )
    keywords = stored.get("keywords")
    result["keywords"] = keywords if isinstance(keywords, str) else ""
    vips = stored.get("vip_users")
    result["vip_users"] = (
        [v for v in vips if isinstance(v, str)] if isinstance(vips, list) else []
    )
    result["timezone"] = user.tz
    return result


def zone_fields(name: str, now: int) -> tuple[str, int]:
    """(tz_label, tz_offset) for a TIMEZONES entry at world time `now`."""
    moment = datetime.fromtimestamp(now, ZoneInfo(name))
    offset = moment.utcoffset()
    standard, daylight = TIMEZONES[name]
    return (daylight if moment.dst() else standard), int(
        offset.total_seconds()
    ) if offset else 0


def authorized(request: Request) -> str:
    header = request.headers.get("authorization", "")
    token = header.removeprefix("Bearer ") if header.startswith("Bearer ") else ""
    if not token or "\0" in token:
        raise HTTPException(status_code=401, detail="Unauthorized")
    return token


async def signed_in(session: AsyncSession, token: str) -> User:
    credential = await session.get(Token, token)
    user = await session.get(User, credential.user_id) if credential else None
    if user is None or user.deleted:
        raise HTTPException(status_code=401, detail="Unauthorized")
    return user


def register_ui_routes(app: FastAPI) -> None:
    @app.api_route("/ui/preferences", methods=["GET", "POST"])
    async def preferences(request: Request) -> dict[str, object]:
        token = authorized(request)
        async with app.state.sessions() as session:
            user = await signed_in(session, token)
            if request.method == "GET":
                return {"ok": True, "preferences": preferences_of(user)}
            try:
                body = await request.json()
            except ValueError:
                body = None
            if not isinstance(body, dict) or not body:
                return {"ok": False, "error": "invalid_arguments"}
            body = dict(body)
            if "timezone" in body:
                zone = body.pop("timezone")
                if zone not in TIMEZONES:
                    return {
                        "ok": False,
                        "error": "invalid_preference",
                        "field": "timezone",
                    }
                user.tz = zone
                user.tz_label, user.tz_offset = zone_fields(zone, await now_s(session))
            if "vip_users" in body:
                vips = body["vip_users"]
                if not isinstance(vips, list) or not all(
                    isinstance(v, str) for v in vips
                ):
                    return {
                        "ok": False,
                        "error": "invalid_preference",
                        "field": "vip_users",
                    }
                for vip in vips:
                    target = await session.get(User, vip)
                    if target is None or vip == user.id or target.is_bot:
                        return {
                            "ok": False,
                            "error": "invalid_preference",
                            "field": "vip_users",
                        }
                body["vip_users"] = list(dict.fromkeys(vips))
            for key, value in body.items():
                if key == "vip_users":
                    continue
                if key in FLAGS:
                    if not isinstance(value, bool):
                        return {
                            "ok": False,
                            "error": "invalid_preference",
                            "field": key,
                        }
                    continue
                if key == "home_show":
                    if not isinstance(value, list) or any(
                        v not in HOME_ITEMS for v in value
                    ):
                        return {
                            "ok": False,
                            "error": "invalid_preference",
                            "field": key,
                        }
                    continue
                if key == "keywords":
                    if not isinstance(value, str) or len(value) > 1000 or "\0" in value:
                        return {
                            "ok": False,
                            "error": "invalid_preference",
                            "field": key,
                        }
                    body[key] = ", ".join(
                        k.strip() for k in value.split(",") if k.strip()
                    )
                    continue
                if key not in PREFERENCES or value not in PREFERENCES[key]:
                    return {"ok": False, "error": "invalid_preference", "field": key}
            stored = {k: v for k, v in preferences_of(user).items() if k != "timezone"}
            user.preferences = {**stored, **body}
            session.add(user)
            await session.commit()
            return {"ok": True, "preferences": preferences_of(user)}

    @app.post("/ui/invite")
    async def invite(request: Request) -> dict[str, object]:
        """Invite People to the workspace: each address becomes a pending member."""
        token = authorized(request)
        try:
            body = await request.json()
        except ValueError:
            body = None
        emails = body.get("emails") if isinstance(body, dict) else None
        if not isinstance(emails, list) or not emails or len(emails) > 100:
            return {"ok": False, "error": "invalid_arguments"}
        async with app.state.sessions() as session:
            user = await signed_in(session, token)
            if user.is_bot or user.is_restricted or user.is_ultra_restricted:
                return {"ok": False, "error": "not_allowed"}
            cleaned: list[str] = []
            for raw in emails:
                email = raw.strip().lower() if isinstance(raw, str) else ""
                if "\0" in email or len(email) > 254 or not EMAIL.fullmatch(email):
                    return {"ok": False, "error": "invalid_email", "email": raw}
                if email not in cleaned:
                    cleaned.append(email)
            existing = (
                await session.exec(
                    select(User).where(func.lower(User.email).in_(cleaned))
                )
            ).all()
            if existing:
                other = existing[0]
                return {
                    "ok": False,
                    "error": "already_invited"
                    if other.is_invited_user
                    else "already_in_team",
                    "email": other.email,
                }
            now, team = await now_s(session), await team_id(session)
            invited = []
            for email in cleaned:
                user_id = "U" + hashlib.sha256(email.encode()).hexdigest()[:8].upper()
                while await session.get(User, user_id) is not None:
                    user_id = (
                        "U" + hashlib.sha256(user_id.encode()).hexdigest()[:8].upper()
                    )
                local = email.split("@", 1)[0]
                member = User(
                    id=user_id,
                    name=re.sub(r"[^a-z0-9._-]", "", local) or user_id.lower(),
                    real_name=local,
                    email=email,
                    is_invited_user=True,
                    invited_by=user.id,
                    invited_at=now,
                )
                session.add(member)
                invited.append(member)
            await session.commit()
            return {"ok": True, "invited": [user_object(m, team) for m in invited]}
