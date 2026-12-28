"""Who follows a thread.

Slack users follow a thread they started, replied in or were mentioned in,
and can turn that off ("Turn off notifications for replies") or back on
("Get notified about new replies"). Explicit choices are ``ThreadSubscription``
rows; replying or being mentioned in a reply follows the thread again.
"""

import re

from sqlalchemy import func, or_
from sqlalchemy.dialects.postgresql import insert
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from chatter.models import Member, Message, ThreadSubscription, User
from chatter.unreads import mention_of

MENTION = re.compile(r"<@([A-Z0-9]+)>")


async def set_following(
    session: AsyncSession, user_id: str, channel_id: str, root: int, following: bool
) -> None:
    statement = insert(ThreadSubscription).values(
        user_id=user_id, channel_id=channel_id, thread_ts=root, following=following
    )
    await session.exec(  # pyright: ignore[reportCallIssue,reportArgumentType]
        statement.on_conflict_do_update(
            index_elements=["user_id", "channel_id", "thread_ts"],
            set_={"following": following},
        )
    )


async def auto_follow(
    session: AsyncSession, channel_id: str, root: int, poster_id: str, text: str
) -> None:
    """A reply follows the thread for its author and the members it mentions."""
    users = {poster_id} | set(MENTION.findall(text or ""))
    members = set(
        (
            await session.exec(
                select(Member.user_id).where(
                    Member.channel_id == channel_id, col(Member.user_id).in_(users)
                )
            )
        ).all()
    )
    for user_id in sorted(users & (members | {poster_id})):
        await set_following(session, user_id, channel_id, root, True)


async def implicit_follows(
    session: AsyncSession, user: User, channel_id: str | None = None
) -> set[tuple[str, int]]:
    root = func.coalesce(Message.thread_ts, Message.ts)
    query = select(Message.channel_id, root).where(
        col(Message.channel_id).in_(
            select(Member.channel_id).where(Member.user_id == user.id)
        ),
        ~col(Message.deleted),
        col(Message.subtype).is_(None),
        or_(col(Message.user_id) == user.id, mention_of(user.id)),
    )
    if channel_id is not None:
        query = query.where(Message.channel_id == channel_id)
    return {
        (channel, int(ts))
        for channel, ts in (await session.exec(query.distinct())).all()
    }


async def following(
    session: AsyncSession, user: User, channel_id: str, root: int
) -> bool:
    row = await session.get(ThreadSubscription, (user.id, channel_id, root))
    if row is not None:
        return row.following
    return (channel_id, root) in await implicit_follows(session, user, channel_id)


async def subscribed_roots(
    session: AsyncSession, user: User, channel_id: str, roots: list[int]
) -> set[int]:
    """Which of these thread roots the user follows (Slack's ``subscribed``)."""
    if not roots:
        return set()
    result = {
        root
        for channel, root in await implicit_follows(session, user, channel_id)
        if root in roots
    }
    for row in (
        await session.exec(
            select(ThreadSubscription).where(
                ThreadSubscription.user_id == user.id,
                ThreadSubscription.channel_id == channel_id,
                col(ThreadSubscription.thread_ts).in_(roots),
            )
        )
    ).all():
        if row.following:
            result.add(row.thread_ts)
        else:
            result.discard(row.thread_ts)
    return result
