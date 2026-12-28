"""Slack-shaped hosted files: upload, share-on-send, access, download, delete.

Bytes live in the world's own Postgres database, so files never cross worlds.
A file is pending (visible only to its uploader) until a message shares it.
"""

import json
import secrets
import uuid
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

from fastapi import FastAPI, Request, Response
from sqlalchemy import func, or_, text
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from chatter.arguments import cursor_page, require, validate_text
from chatter.clock import world_us
from chatter.conversations import chat_post_message
from chatter.file_store import (
    INLINE_IMAGES,
    base_url,
    classify,
    delete_rows,
    file_object,
    pending_files,
)
from chatter.models import File, FileContent, Member, User
from chatter.ui_auth import find_user
from chatter.wire import ApiError

MAX_BYTES = 50 * 1024 * 1024


@dataclass(frozen=True)
class UploadedPart:
    """A multipart file field; JSON/form text can never produce this type."""

    filename: str
    content_type: str
    data: bytes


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
    now = await world_us(session)
    latest = (await session.exec(select(func.max(File.created_us)))).one()
    return max(now, (latest or 0) + 1)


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


async def post_with_files(
    session: AsyncSession,
    user: User,
    rows: list[File],
    channel: Any,
    comment: Any,
    thread_ts: Any,
) -> None:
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
            raise TypeError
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

    async def serve(request: Request, file_id: str, download: bool) -> Response:
        async with app.state.sessions() as session:
            user = await find_user(request, session)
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
