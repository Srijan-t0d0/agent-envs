"""Canonical forwarding snapshots and private message-link helpers."""

import copy
import re
from typing import Any
from urllib.parse import urlencode

from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from chatter.models import Channel, Member, Message, User, WorldMeta
from chatter.wire import ApiError, make_ts, ts_key


def source_timestamp(value: Any) -> int:
    if not isinstance(value, str):
        raise ApiError("invalid_arguments")
    try:
        seconds, micros = ts_key(value)
        result = seconds * 1_000_000 + micros
        if result > 2**63 - 1:
            raise ValueError
        return result
    except ValueError as exc:
        raise ApiError("invalid_arguments") from exc


async def build_source(
    session: AsyncSession, user: User, channel_id: str, ts: str, *, immediate: bool
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Authorize the actual wrapper before inspecting or copying its snapshot."""
    channel = await session.get(Channel, channel_id, populate_existing=True)
    member = await session.get(Member, (channel_id, user.id), populate_existing=True)
    if channel is None or member is None:
        raise ApiError("channel_not_found")
    if channel.kind not in ("im", "channel"):
        raise ApiError("invalid_channel_type")
    original = await session.get(
        Message, (channel_id, source_timestamp(ts)), populate_existing=True
    )
    if original is None or original.deleted or original.subtype is not None:
        raise ApiError("message_not_found")
    author = await session.get(User, original.user_id)
    assert author is not None
    canonical_ts = make_ts(original.ts, None)
    parent = (
        make_ts(original.thread_ts, None) if original.thread_ts is not None else None
    )
    url = await session.get(WorldMeta, "url")
    base = url.value if url else "https://chatter.test/"
    permalink = (
        f"{base.rstrip('/')}/archives/{channel.id}/p{canonical_ts.replace('.', '')}"
    )
    if parent is not None:
        permalink += "?" + urlencode({"thread_ts": parent, "cid": channel.id})
    author_name = author.display_name or author.real_name or author.name
    if channel.kind == "im":
        participants = (
            await session.exec(
                select(User)
                .join(Member, Member.user_id == User.id)
                .where(Member.channel_id == channel.id)
                .order_by(User.id)
            )
        ).all()
        other = next(
            (person for person in participants if person.id != author.id), author
        )
        other_name = other.display_name or other.real_name or other.name
        label = f"{author_name} with {other_name}"
    else:
        label = f"{author_name} in #{channel.name}"
    ref = {
        "source_channel": channel.id,
        "source_ts": canonical_ts,
        "source_thread_ts": parent,
        "permalink": permalink,
        "label": label,
    }
    if (
        original.forward_snapshot is not None
        and original.text == ""
        and not original.blocks
    ):
        return ref, copy.deepcopy(original.forward_snapshot)
    thread_ts = parent
    if immediate and thread_ts is None:
        live_reply = (
            await session.exec(
                select(Message.ts)
                .where(
                    Message.channel_id == channel.id,
                    Message.thread_ts == original.ts,
                    ~col(Message.deleted),
                )
                .limit(1)
            )
        ).first()
        if live_reply is not None:
            thread_ts = canonical_ts
    snapshot_link = permalink
    if thread_ts is not None and parent is None:
        snapshot_link += "?" + urlencode({"thread_ts": thread_ts, "cid": channel.id})
    snapshot = {
        "channel": channel.id,
        "ts": canonical_ts,
        "thread_ts": thread_ts,
        "user": original.user_id,
        "author_name": author_name,
        "text": original.text,
        "blocks": copy.deepcopy(original.blocks),
        "kind": channel.kind,
        "label": "Direct Message" if channel.kind == "im" else channel.name,
        "permalink": snapshot_link,
        "is_private": channel.kind == "im" or channel.is_private,
    }
    return ref, snapshot


async def snapshot_projection(
    session: AsyncSession, user: User, snapshot: dict[str, Any], *, cached: bool = False
) -> dict[str, Any]:
    projected = copy.deepcopy(snapshot)
    projected["origin_deleted"] = False
    member = await session.get(
        Member, (snapshot["channel"], user.id), populate_existing=True
    )
    if snapshot["is_private"] and member is None and snapshot["kind"] == "channel":
        projected["label"] = "Private channel"
    if not cached and member is not None:
        deleted = (
            await session.exec(
                select(Message.deleted).where(
                    Message.channel_id == snapshot["channel"],
                    Message.ts == source_timestamp(snapshot["ts"]),
                )
            )
        ).first()
        projected["origin_deleted"] = deleted is True
    return projected


async def build_message_link(
    session: AsyncSession, user: User, channel: str, ts: str
) -> dict[str, Any]:
    ref, snapshot = await build_source(session, user, channel, ts, immediate=False)
    return {**ref, "preview": snapshot, "preview_enabled": True}


def cached_link_projection(link: dict[str, Any] | None) -> dict[str, Any] | None:
    result = copy.deepcopy(link)
    if result is not None and result["preview"] is not None:
        result["preview"]["origin_deleted"] = False
    return result


async def message_link_projection(
    session: AsyncSession, user: User, link: dict[str, Any]
) -> dict[str, Any]:
    result = cached_link_projection(link)
    assert result is not None
    source = await session.get(
        Channel, result["source_channel"], populate_existing=True
    )
    member = (
        await session.get(Member, (source.id, user.id), populate_existing=True)
        if source is not None
        else None
    )
    if source is None or (
        (source.is_private or source.kind == "im") and member is None
    ):
        result["label"] = "Private message"
    elif member is not None and result["label"] != "Private message":
        deleted = (
            await session.exec(
                select(Message.deleted).where(
                    Message.channel_id == source.id,
                    Message.ts == source_timestamp(result["source_ts"]),
                )
            )
        ).first()
        if deleted is True:
            result["label"] = "Slack"
    if result["preview"] is not None:
        result["preview"] = await snapshot_projection(
            session, user, result["preview"], cached=True
        )
    return result


async def project_private_payload(session: AsyncSession, user: User, value: Any) -> Any:
    if isinstance(value, list):
        return [await project_private_payload(session, user, item) for item in value]
    if not isinstance(value, dict):
        return value
    result = {}
    for key, item in value.items():
        if key == "message_link" and item is not None:
            result[key] = await message_link_projection(session, user, item)
        else:
            result[key] = await project_private_payload(session, user, item)
    return result


async def lock_channels(session: AsyncSession, channel_ids: set[str]) -> None:
    for channel_id in sorted(channel_ids):
        await session.exec(
            select(Channel)
            .where(Channel.id == channel_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )


def body_contains_canonical_link(
    text: str, blocks: list[dict[str, Any]] | None, url: str
) -> bool:
    pattern = r"(?<![\w/])" + re.escape(url) + r"(?![\w/?#=&.%+-])"

    def contains(node: Any) -> bool:
        if isinstance(node, list):
            return any(contains(item) for item in node)
        if isinstance(node, dict):
            if node.get("type") == "link" and node.get("url") == url:
                return True
            if node.get("type") in ("text", "plain_text"):
                return bool(re.search(pattern, node.get("text", "")))
            return contains(node.get("elements", []))
        return False

    return contains(blocks) if blocks else bool(re.search(pattern, text))


def append_link(
    text: str, blocks: list[dict[str, Any]] | None, link: dict[str, Any]
) -> tuple[str, list[dict[str, Any]]]:
    from chatter.rich_text import fallback

    result = copy.deepcopy(blocks) if blocks is not None else []
    if not blocks and text:
        result.append(
            {
                "type": "rich_text",
                "elements": [
                    {
                        "type": "rich_text_section",
                        "elements": [{"type": "text", "text": text}],
                    }
                ],
            }
        )
    if not body_contains_canonical_link(text, result, link["permalink"]):
        result.append(
            {
                "type": "rich_text",
                "elements": [
                    {
                        "type": "rich_text_section",
                        "elements": [{"type": "link", "url": link["permalink"]}],
                    }
                ],
            }
        )
    escaped = (
        link["permalink"]
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )
    return fallback(result).replace(f"<{escaped}|{escaped}>", link["permalink"]), result


def sync_existing_link_body(
    link: dict[str, Any] | None,
    text: str,
    blocks: list[dict[str, Any]] | None,
    *,
    remove_link_preview: bool = False,
) -> dict[str, Any] | None:
    if link is None or not body_contains_canonical_link(
        text, blocks, link["permalink"]
    ):
        return None
    result = copy.deepcopy(link)
    if remove_link_preview:
        result["preview_enabled"] = False
        result["preview"] = None
    return result


async def resolve_delivery_link(
    session: AsyncSession, user: User, link: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    result = copy.deepcopy(link)
    result["preview"] = None
    if not result["preview_enabled"]:
        return result, None
    try:
        ref, snapshot = await build_source(
            session, user, link["source_channel"], link["source_ts"], immediate=False
        )
    except ApiError as exc:
        if exc.code not in {
            "channel_not_found",
            "message_not_found",
            "invalid_channel_type",
        }:
            raise
        result["label"] = "Private message"
        return result, None
    result.update(ref)
    return result, snapshot
