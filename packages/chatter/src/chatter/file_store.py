"""File rows: how they are described, attached to a message and deleted."""

import json
import mimetypes
from typing import Any
from urllib.parse import quote

from sqlalchemy import delete
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from chatter.arguments import validate_text
from chatter.models import Channel, File, FileContent, User, WorldMeta
from chatter.wire import ApiError, make_ts

MAX_FILES_PER_MESSAGE = 10

TYPES = {
    "png": ("png", "PNG"),
    "jpg": ("jpg", "JPEG"),
    "jpeg": ("jpg", "JPEG"),
    "gif": ("gif", "GIF"),
    "webp": ("webp", "WebP"),
    "txt": ("text", "Plain Text"),
    "log": ("text", "Plain Text"),
    "md": ("markdown", "Markdown (raw)"),
    "csv": ("csv", "CSV"),
    "json": ("json", "JSON"),
    "pdf": ("pdf", "PDF"),
    "zip": ("zip", "Zip"),
    "html": ("html", "HTML"),
    "py": ("python", "Python"),
    "js": ("javascript", "JavaScript"),
    "ts": ("typescript", "TypeScript"),
    "docx": ("docx", "Word Document"),
    "xlsx": ("xlsx", "Excel Spreadsheet"),
}
# Only raster images render inline; everything else downloads (no stored XSS).
INLINE_IMAGES = {"image/png", "image/jpeg", "image/gif", "image/webp"}


def classify(name: str, content_type: str = "") -> tuple[str, str, str]:
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    filetype, pretty = TYPES.get(ext, (ext or "binary", ext.upper() or "Binary"))
    mimetype = content_type.split(";")[0].strip().lower()
    if not mimetype or mimetype == "application/octet-stream":
        mimetype = mimetypes.guess_type(name)[0] or "application/octet-stream"
    return mimetype, filetype, pretty


def base_url(session: AsyncSession) -> str:
    return str(session.info.get("base_url", ""))


async def file_object(session: AsyncSession, row: File) -> dict[str, Any]:
    if row.deleted:
        return {"id": row.id, "mode": "tombstone"}
    base = base_url(session)
    name = quote(row.name)
    url = f"{base}/files-pri/{row.id}/{name}"
    _, _, pretty = classify(row.name, row.mimetype)
    team = await session.get(WorldMeta, "team_id")
    created = row.created_us // 1_000_000
    result: dict[str, Any] = {
        "id": row.id,
        "created": created,
        "timestamp": created,
        "name": row.name,
        "title": row.title,
        "mimetype": row.mimetype,
        "filetype": row.filetype,
        "pretty_type": pretty,
        "user": row.user_id,
        "user_team": team.value if team else "",
        "editable": False,
        "size": row.size,
        "mode": "hosted",
        "is_external": False,
        "external_type": "",
        "is_public": False,
        "public_url_shared": False,
        "display_as_bot": False,
        "username": "",
        "url_private": url,
        "url_private_download": f"{base}/files-pri/{row.id}/download/{name}",
        "permalink": f"{base}/files/{row.user_id}/{row.id}/{name}",
        "channels": [],
        "groups": [],
        "ims": [],
        "shares": {},
        "comments_count": 0,
        "has_rich_preview": False,
        "file_access": "visible",
    }
    if row.mimetype in INLINE_IMAGES:
        for size in (64, 80, 160, 360, 480, 720):
            result[f"thumb_{size}"] = url
    if row.channel_id is not None and row.message_ts is not None:
        channel = await session.get(Channel, row.channel_id)
        assert channel is not None
        public = channel.kind == "channel" and not channel.is_private
        result["is_public"] = public
        key = "channels" if public else "ims" if channel.kind == "im" else "groups"
        result[key] = [channel.id]
        share: dict[str, Any] = {
            "ts": make_ts(row.message_ts, None),
            "channel_name": channel.name,
            "team_id": result["user_team"],
        }
        if row.thread_ts is not None:
            share["thread_ts"] = make_ts(row.thread_ts, None)
        result["shares"] = {"public" if public else "private": {channel.id: [share]}}
    return result


async def message_files(
    session: AsyncSession, channel_id: str, page_ts: list[int]
) -> dict[int, list[dict[str, Any]]]:
    rows = (
        await session.exec(
            select(File)
            .where(File.channel_id == channel_id, col(File.message_ts).in_(page_ts))
            .order_by(col(File.created_us))
        )
    ).all()
    grouped: dict[int, list[dict[str, Any]]] = {}
    for row in rows:
        assert row.message_ts is not None
        grouped.setdefault(row.message_ts, []).append(await file_object(session, row))
    return grouped


async def pending_files(session: AsyncSession, user: User, file_ids: Any) -> list[File]:
    """Lock the uploader's unshared files for one message, in given order."""
    if isinstance(file_ids, str):
        try:
            file_ids = (
                json.loads(file_ids)
                if file_ids.startswith("[")
                else file_ids.split(",")
            )
        except ValueError:
            raise ApiError("invalid_arguments") from None
    if (
        not isinstance(file_ids, list)
        or not file_ids
        or len(file_ids) > MAX_FILES_PER_MESSAGE
        or len(set(map(str, file_ids))) != len(file_ids)
    ):
        raise ApiError("invalid_arguments")
    rows = []
    for file_id in file_ids:
        if not isinstance(file_id, str) or not file_id.strip():
            raise ApiError("invalid_arguments")
        validate_text(file_id, "invalid_arguments")
        row = (
            await session.exec(
                select(File).where(File.id == file_id.strip()).with_for_update()
            )
        ).first()
        if row is None or row.user_id != user.id:
            raise ApiError("file_not_found")
        if row.deleted:
            raise ApiError("file_deleted")
        if not row.uploaded:
            raise ApiError("file_upload_incomplete")
        if row.channel_id is not None:
            raise ApiError("already_shared")
        rows.append(row)
    return rows


def share(rows: list[File], channel_id: str, ts: int, thread_ts: int | None) -> None:
    for row in rows:
        row.channel_id = channel_id
        row.message_ts = ts
        row.thread_ts = thread_ts


async def delete_rows(session: AsyncSession, rows: list[File]) -> None:
    for row in rows:
        row.deleted = True
        session.add(row)
    if rows:
        await session.execute(  # ty: ignore[deprecated]
            delete(FileContent).where(
                col(FileContent.file_id).in_([row.id for row in rows])
            )
        )
