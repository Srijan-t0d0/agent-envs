"""Slack-style permalinks to messages."""

from urllib.parse import urlencode

from sqlmodel.ext.asyncio.session import AsyncSession

from chatter.models import Message, WorldMeta
from chatter.wire import make_ts


async def workspace_url(session: AsyncSession) -> str:
    url = await session.get(WorldMeta, "url")
    return (url.value if url else "https://chatter.test/").rstrip("/")


def message_url(base: str, channel_id: str, ts: int, thread_ts: int | None) -> str:
    link = f"{base}/archives/{channel_id}/p{make_ts(ts, None).replace('.', '')}"
    if thread_ts is not None:
        query = {"thread_ts": make_ts(thread_ts, None), "cid": channel_id}
        link += "?" + urlencode(query)
    return link


async def permalink(session: AsyncSession, channel_id: str, ts: int) -> str:
    base = await workspace_url(session)
    row = await session.get(Message, (channel_id, ts))
    return message_url(base, channel_id, ts, row.thread_ts if row else None)
