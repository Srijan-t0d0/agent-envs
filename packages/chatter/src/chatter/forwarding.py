"""Canonical forwarding snapshots and private message-link helpers."""

import copy
import re
from typing import Any

from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from chatter.arguments import timestamp_value
from chatter.links import message_url, workspace_url
from chatter.models import (
    Channel,
    ForwardSnapshot,
    Member,
    Message,
    MessageLink,
    MessageReference,
    User,
)
from chatter.wire import ApiError, make_ts


async def build_source(
    session: AsyncSession, user: User, channel_id: str, ts: Any, *, immediate: bool
) -> tuple[MessageReference, ForwardSnapshot]:
    """Authorize the actual wrapper before inspecting or copying its snapshot."""
    channel = await session.get(Channel, channel_id, populate_existing=True)
    member = await session.get(Member, (channel_id, user.id), populate_existing=True)
    if channel is None or member is None:
        raise ApiError("channel_not_found")
    if channel.kind not in ("im", "channel"):
        raise ApiError("invalid_channel_type")
    original = await session.get(
        Message,
        (channel_id, timestamp_value(ts, "invalid_arguments")),
        populate_existing=True,
    )
    if original is None or original.deleted or original.subtype is not None:
        raise ApiError("message_not_found")
    author = await session.get(User, original.user_id)
    assert author is not None
    canonical_ts = make_ts(original.ts, None)
    parent = (
        make_ts(original.thread_ts, None) if original.thread_ts is not None else None
    )
    base = await workspace_url(session)
    permalink = message_url(base, channel.id, original.ts, original.thread_ts)
    author_name = author.display_name or author.real_name or author.name
    if channel.kind == "im":
        participants = (
            await session.exec(
                select(User)
                .join(Member, col(Member.user_id) == User.id)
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
    ref: MessageReference = {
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
        snapshot_link = message_url(base, channel.id, original.ts, original.ts)
    snapshot: ForwardSnapshot = {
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
    session: AsyncSession,
    user: User,
    snapshot: ForwardSnapshot,
    *,
    cached: bool = False,
) -> dict[str, Any]:
    projected: dict[str, Any] = {**copy.deepcopy(snapshot), "origin_deleted": False}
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
                    Message.ts == timestamp_value(snapshot["ts"], "invalid_arguments"),
                )
            )
        ).first()
        projected["origin_deleted"] = deleted is True
    return projected


async def build_message_link(
    session: AsyncSession, user: User, channel: str, ts: Any
) -> MessageLink:
    ref, snapshot = await build_source(session, user, channel, ts, immediate=False)
    return {**ref, "preview": snapshot, "preview_enabled": True}


def cached_link_projection(link: MessageLink | None) -> dict[str, Any] | None:
    if link is None:
        return None
    result: dict[str, Any] = {**copy.deepcopy(link)}
    if result["preview"] is not None:
        result["preview"]["origin_deleted"] = False
    return result


async def message_link_projection(
    session: AsyncSession, user: User, link: MessageLink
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
                    Message.ts
                    == timestamp_value(result["source_ts"], "invalid_arguments"),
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


async def project_links(session: AsyncSession, user: User, value: Any) -> Any:
    if isinstance(value, list):
        return [await project_links(session, user, item) for item in value]
    if isinstance(value, dict):
        return await project_private_payload(session, user, value)
    return value


async def project_private_payload(
    session: AsyncSession, user: User, payload: dict[str, Any]
) -> dict[str, Any]:
    """Redact every stored message link, at any depth, for this viewer."""
    result = {}
    for key, item in payload.items():
        if key == "message_link" and item is not None:
            result[key] = await message_link_projection(session, user, item)
        else:
            result[key] = await project_links(session, user, item)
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
    text: str, blocks: list[dict[str, Any]] | None, link: MessageReference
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
    link: MessageLink | None,
    text: str,
    blocks: list[dict[str, Any]] | None,
    *,
    remove_link_preview: bool = False,
) -> MessageLink | None:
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
    session: AsyncSession, user: User, link: MessageLink
) -> tuple[MessageLink, ForwardSnapshot | None]:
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
    return {**result, **ref}, snapshot
