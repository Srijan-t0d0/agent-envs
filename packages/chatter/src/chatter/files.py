"""Slack-shaped hosted files: upload, share-on-send, access, download, delete.

Bytes live in the world's own Postgres database, so files never cross worlds.
A file is pending (visible only to its uploader) until a message shares it.
"""

import json
import mimetypes
import secrets
import uuid
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

from fastapi import FastAPI, Request, Response
from sqlalchemy import delete, func, or_, text
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from chatter.arguments import require, validate_text
from chatter.models import Channel, File, FileContent, Member, Token, User, WorldMeta
from chatter.wire import ApiError, make_ts

MAX_BYTES = 50 * 1024 * 1024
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


@dataclass(frozen=True)
class UploadedPart:
    """A multipart file field; JSON/form text can never produce this type."""

    filename: str
    content_type: str
    data: bytes


def classify(name: str, content_type: str = "") -> tuple[str, str, str]:
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    filetype, pretty = TYPES.get(ext, (ext or "binary", ext.upper() or "Binary"))
    mimetype = content_type.split(";")[0].strip().lower()
    if not mimetype or mimetype == "application/octet-stream":
        mimetype = mimetypes.guess_type(name)[0] or "application/octet-stream"
    return mimetype, filetype, pretty


def base_url(session: AsyncSession) -> str:
    return str(session.info.get("base_url", ""))


def file_id_arg(args: dict[str, Any], key: str = "file") -> str:
    value = require(args, key)
    if not isinstance(value, str) or not value:
        raise ApiError("invalid_arguments")
    validate_text(value, "invalid_arguments")
    return value


def clean_name(value: Any, fallback: str) -> str:
    if value is None or value == "":
        return fallback
    if not isinstance(value, str) or len(value) > 255:
        raise ApiError("invalid_arguments")
    validate_text(value, "invalid_arguments")
    name = value.replace("/", "_").replace("\\", "_").strip()
    return name or fallback


async def next_created(session: AsyncSession) -> int:
    # Serialize creation so concurrent uploads under a frozen clock never tie.
    await session.execute(text("SELECT pg_advisory_xact_lock(4604)"))  # ty: ignore[deprecated]
    clock = await session.get(WorldMeta, "clock_us")
    assert clock is not None
    latest = (await session.exec(select(func.max(File.created_us)))).one()
    return max(int(clock.value), (latest or 0) + 1)


async def new_file(
    session: AsyncSession,
    user: User,
    name: str,
    title: str,
    content_type: str = "",
    data: bytes | None = None,
) -> File:
    mimetype, filetype, _ = classify(name, content_type)
    row = File(
        id="F" + uuid.uuid4().hex[:10].upper(),
        user_id=user.id,
        created_us=await next_created(session),
        name=name,
        title=title,
        mimetype=mimetype,
        filetype=filetype,
        size=len(data) if data is not None else 0,
        uploaded=data is not None,
    )
    session.add(row)
    await session.flush()
    if data is not None:
        session.add(FileContent(file_id=row.id, data=data))
    return row


async def accessible(session: AsyncSession, user: User, row: File | None) -> bool:
    if row is None:
        return False
    if row.user_id == user.id:
        return True
    if row.channel_id is None:
        return False
    return await session.get(Member, (row.channel_id, user.id)) is not None


async def visible_file(
    session: AsyncSession, user: User, file_id: str, *, lock: bool = False
) -> File:
    query = select(File).where(File.id == file_id)
    if lock:
        query = query.with_for_update()
    row = (await session.exec(query)).first()
    if not await accessible(session, user, row):
        raise ApiError("file_not_found")
    assert row is not None
    if row.deleted:
        raise ApiError("file_deleted")
    return row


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


async def post_with_files(
    session: AsyncSession,
    user: User,
    rows: list[File],
    channel: Any,
    comment: Any,
    thread_ts: Any,
) -> None:
    from chatter.conversations import chat_post_message

    if not isinstance(channel, str) or "," in channel:
        # Sharing one upload into several conversations is not supported.
        raise ApiError("invalid_arguments")
    args: dict[str, Any] = {"channel": channel, "text": comment or ""}
    if thread_ts:
        args["thread_ts"] = thread_ts
    await chat_post_message(session, user, args, commit=False, trusted_files=rows)


async def files_upload(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    part = args.get("file")
    content = args.get("content")
    if isinstance(part, UploadedPart):
        data, filename, content_type = part.data, part.filename, part.content_type
    elif isinstance(content, str) and content:
        validate_text(content, "invalid_arguments")
        data, filename, content_type = content.encode("utf-8"), "", "text/plain"
    else:
        raise ApiError("no_file_data")
    if len(data) > MAX_BYTES:
        raise ApiError("file_too_large")
    name = clean_name(args.get("filename"), clean_name(filename, "file"))
    if content_type == "text/plain" and "." not in name:
        name = name if name != "file" else "file.txt"
    title = clean_name(args.get("title"), name)
    row = await new_file(session, user, name, title, content_type, data)
    channels = args.get("channels") or args.get("channel")
    if channels:
        await post_with_files(
            session,
            user,
            [row],
            channels,
            args.get("initial_comment"),
            args.get("thread_ts"),
        )
    await session.commit()
    return {"file": await file_object(session, row)}


async def files_get_upload_url_external(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    name = clean_name(require(args, "filename"), "")
    if not name:
        raise ApiError("invalid_arguments")
    length = require(args, "length")
    try:
        if isinstance(length, bool) or int(length) < 1 or int(length) > MAX_BYTES:
            raise ValueError
    except (TypeError, ValueError):
        raise ApiError("invalid_arguments") from None
    row = await new_file(session, user, name, name)
    row.upload_token = secrets.token_urlsafe(24)
    session.add(row)
    await session.commit()
    return {
        "upload_url": f"{base_url(session)}/upload/v1/{row.upload_token}",
        "file_id": row.id,
    }


async def files_complete_upload_external(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    raw = require(args, "files")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            raise ApiError("invalid_arguments") from None
    if not isinstance(raw, list) or not all(
        isinstance(item, dict) and isinstance(item.get("id"), str) for item in raw
    ):
        raise ApiError("invalid_arguments")
    rows = await pending_files(session, user, [item["id"] for item in raw])
    for row, item in zip(rows, raw, strict=True):
        if item.get("title"):
            row.title = clean_name(item["title"], row.name)
        session.add(row)
    channel = args.get("channel_id") or args.get("channels")
    if channel:
        await post_with_files(
            session,
            user,
            rows,
            channel,
            args.get("initial_comment"),
            args.get("thread_ts"),
        )
    await session.commit()
    return {"files": [await file_object(session, row) for row in rows]}


async def files_info(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    row = await visible_file(session, user, file_id_arg(args))
    return {
        "file": await file_object(session, row),
        "comments": [],
        "response_metadata": {"next_cursor": ""},
    }


def positive(args: dict[str, Any], key: str, default: int, cap: int) -> int:
    value = args.get(key, default)
    try:
        if isinstance(value, bool):
            raise ValueError
        return max(1, min(int(value), cap))
    except (TypeError, ValueError):
        raise ApiError("invalid_arguments") from None


async def files_list(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    joined = select(Member.channel_id).where(Member.user_id == user.id)
    query = select(File).where(
        ~col(File.deleted),
        col(File.channel_id).is_not(None),
        or_(col(File.channel_id).in_(joined), col(File.user_id) == user.id),
    )
    if args.get("channel"):
        query = query.where(File.channel_id == args["channel"])
    if args.get("user"):
        query = query.where(File.user_id == args["user"])
    types = args.get("types") or "all"
    if not isinstance(types, str):
        raise ApiError("invalid_arguments")
    kinds = {kind.strip() for kind in types.split(",")}
    if "all" not in kinds:
        conditions = []
        if "images" in kinds:
            conditions.append(col(File.mimetype).startswith("image/"))
        if "pdfs" in kinds:
            conditions.append(col(File.filetype) == "pdf")
        if "snippets" in kinds or "text" in kinds:
            conditions.append(col(File.mimetype).startswith("text/"))
        if not conditions:
            raise ApiError("unknown_type")
        query = query.where(or_(*conditions))
    for key, op in (("ts_from", "ge"), ("ts_to", "le")):
        if args.get(key) not in (None, "", "0", 0):
            bound = positive(args, key, 0, 2**40) * 1_000_000
            query = query.where(
                col(File.created_us) >= bound
                if op == "ge"
                else col(File.created_us) < bound + 1_000_000
            )
    rows = list((await session.exec(query.order_by(col(File.created_us).desc()))).all())
    count = positive(args, "count", 100, 1000)
    page = positive(args, "page", 1, 2**31)
    total = len(rows)
    next_cursor = ""
    if "cursor" in args or "limit" in args:
        from chatter.apps import cursor_page

        selected, next_cursor = cursor_page(rows, args)
    else:
        selected = rows[(page - 1) * count : page * count]
    return {
        "files": [await file_object(session, row) for row in selected],
        "paging": {
            "count": count,
            "total": total,
            "page": page,
            "pages": max(1, -(-total // count)),
        },
        "response_metadata": {"next_cursor": next_cursor},
    }


async def files_delete(
    session: AsyncSession, user: User, args: dict[str, Any]
) -> dict[str, Any]:
    row = await visible_file(session, user, file_id_arg(args), lock=True)
    if row.user_id != user.id:
        raise ApiError("cant_delete_file")
    await delete_rows(session, [row])
    await session.commit()
    return {}


METHODS = {
    "files.upload": files_upload,
    "files.getUploadURLExternal": files_get_upload_url_external,
    "files.completeUploadExternal": files_complete_upload_external,
    "files.info": files_info,
    "files.list": files_list,
    "files.delete": files_delete,
}


def register_routes(app: FastAPI) -> None:
    """Authenticated byte download and the external upload target."""

    async def authenticated(request: Request, session: AsyncSession) -> User | None:
        header = request.headers.get("authorization", "")
        token = header.removeprefix("Bearer ") if header.startswith("Bearer ") else ""
        if not token or "\0" in token:
            return None
        credential = await session.get(Token, token)
        user = await session.get(User, credential.user_id) if credential else None
        return None if user is None or user.deleted else user

    async def serve(request: Request, file_id: str, download: bool) -> Response:
        async with app.state.sessions() as session:
            user = await authenticated(request, session)
            if user is None:
                return Response("Unauthorized", status_code=401)
            row = await session.get(File, file_id)
            if row is None or row.deleted or not await accessible(session, user, row):
                return Response("File not found", status_code=404)
            content = await session.get(FileContent, file_id)
            if content is None:
                return Response("File not found", status_code=404)
            inline = not download and row.mimetype in INLINE_IMAGES
            disposition = "inline" if inline else "attachment"
            return Response(
                content.data,
                media_type=row.mimetype,
                headers={
                    "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(row.name)}",
                    "X-Content-Type-Options": "nosniff",
                    "Content-Security-Policy": "sandbox",
                    "Cache-Control": "private, no-store",
                },
            )

    @app.get("/files-pri/{file_id}/download/{name}")
    async def download(file_id: str, name: str, request: Request) -> Response:
        return await serve(request, file_id, True)

    @app.get("/files-pri/{file_id}/{name}")
    async def view(file_id: str, name: str, request: Request) -> Response:
        return await serve(request, file_id, False)

    @app.post("/upload/v1/{token}")
    async def external_upload(token: str, request: Request) -> Response:
        content_type = request.headers.get("content-type", "")
        if content_type.startswith("multipart/form-data"):
            form = await request.form()
            part = form.get("file") or form.get("filename")
            data = await part.read() if hasattr(part, "read") else None  # type: ignore[union-attr]
        else:
            data = await request.body()
        if data is None or len(data) > MAX_BYTES:
            return Response("Bad upload", status_code=400)
        async with app.state.sessions() as session:
            row = (
                await session.exec(
                    select(File).where(File.upload_token == token).with_for_update()
                )
            ).first()
            if row is None or row.deleted or row.uploaded:
                return Response("Not found", status_code=404)
            row.size = len(data)
            row.uploaded = True
            row.upload_token = None
            session.add(row)
            session.add(FileContent(file_id=row.id, data=data))
            await session.commit()
            return Response(f"OK - {len(data)}", media_type="text/plain")
