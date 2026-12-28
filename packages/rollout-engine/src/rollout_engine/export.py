"""Export bounded, synthetic attempt evidence without runtime credentials."""

import io
import json
import math
import os
import re
import stat
import tarfile
import tempfile
from pathlib import Path, PurePosixPath
from typing import Any

_SECRET_KEY = re.compile(
    r"password|token|secret|api[_-]?key|authorization", re.IGNORECASE
)
_SECRET_TEXT = re.compile(
    r"(?:sk-[A-Za-z0-9_-]{8,}|xox[pbarso]-[A-Za-z0-9-]{8,}|Bearer\s+\S+|[a-z][a-z0-9+.-]*://[^\s/\"']+:[^\s/@\"']+@)",
    re.IGNORECASE,
)
_ID = re.compile(r"[0-9a-fA-F]{32}\Z")
_OBS = re.compile(r"obs-[0-9]{4,}\Z")


def _scan(value: Any, secrets: list[str], path: tuple[str, ...] = ()) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            name = str(key)
            count = name.endswith("_tokens") and (
                item is None
                or type(item) is int
                or (type(item) is float and math.isfinite(item))
            )
            # Token data for a trainer: numbers only, so no credential fits in it.
            numbers = (
                (name == "record_tokens" and isinstance(item, bool))
                or (name == "tokens" and isinstance(item, dict))
                or (
                    name in {"prompt_token_ids", "reply_token_ids"}
                    and isinstance(item, list)
                    and all(type(entry) is int for entry in item)
                )
            )
            hashes = (
                name == "token"
                and path[-1:] == ("tables",)
                and isinstance(item, list)
                and all(
                    isinstance(entry, str) and re.fullmatch(r"[0-9a-f]{64}", entry)
                    for entry in item
                )
            )
            if _SECRET_KEY.search(name) and not (count or hashes or numbers):
                raise ValueError("Credential-bearing key in export")
            _scan(item, secrets, (*path, name))
    elif isinstance(value, list):
        for item in value:
            _scan(item, secrets, path)
    elif isinstance(value, str) and (
        _SECRET_TEXT.search(value) or any(secret in value for secret in secrets)
    ):
        raise ValueError("Credential detected in export")


def _safe_path(value: str) -> str:
    if not value or "\x00" in value or "\\" in value:
        raise ValueError("Invalid archive path")
    path = PurePosixPath(value)
    if path.is_absolute() or any(part in ("..", ".") for part in value.split("/")):
        raise ValueError("Invalid archive path")
    return str(path)


def _open_dir(path: Path) -> int | None:
    if ".." in path.parts:
        raise ValueError("Parent traversal in runtime root")
    parts = Path(os.path.abspath(path)).parts
    fd = os.open(parts[0], os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for part in parts[1:]:
            try:
                next_fd = os.open(
                    part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd
                )
            except FileNotFoundError:
                os.close(fd)
                return None
            os.close(fd)
            fd = next_fd
        return fd
    except BaseException:
        os.close(fd)
        raise


def _references(value: Any, parent: str, refs: set[str], key: str = "") -> None:
    if isinstance(value, dict):
        for name, item in value.items():
            _references(item, parent, refs, name)
    elif isinstance(value, list):
        for item in value:
            _references(item, parent, refs, key)
    elif isinstance(value, str):
        if (
            key == "observation_id"
            or key.endswith("_observation_id")
            or key == "image_observations"
        ) and _OBS.fullmatch(value):
            refs.add(_safe_path(f"{parent}/{value}.png".lstrip("/")))
        elif key in {"image", "image_path", "screenshot"} and value.endswith(".png"):
            safe_value = _safe_path(value)
            refs.add(_safe_path(f"{parent}/{safe_value}") if parent else safe_value)


def export_attempts(
    root: Path,
    rows: list[dict[str, Any]],
    metadata_path: Path,
    archive_path: Path,
    max_bytes: int = 256 * 1024 * 1024,
) -> dict[str, Any]:
    """Write metadata and a gzip tar; raise on unsafe evidence or size overflow."""
    if not isinstance(max_bytes, int) or isinstance(max_bytes, bool) or max_bytes <= 0:
        raise ValueError("Invalid byte cap")
    root_resolved = root.resolve()
    outputs = [metadata_path, archive_path]
    resolved = [path.resolve() for path in outputs]
    if resolved[0] == resolved[1] or any(
        path == root_resolved or root_resolved in path.parents for path in resolved
    ):
        raise ValueError("Output paths must be distinct and outside runtime root")
    if any(os.path.lexists(path) for path in outputs):
        raise FileExistsError("Export output already exists")
    secrets = [
        value
        for key, value in os.environ.items()
        if re.search(r"KEY|TOKEN|PASSWORD|SECRET", key, re.IGNORECASE)
        and len(value) >= 8
    ]
    clean_rows = []
    ids: set[str] = set()
    for row in rows:
        ident = row.get("id")
        if (
            not isinstance(ident, str)
            or not _ID.fullmatch(ident)
            or row.get("artifact_relative") != ident
            or ident in ids
        ):
            raise ValueError("Invalid attempt ID or artifact path")
        ids.add(ident)
        clean = {
            key: value
            for key, value in row.items()
            if key not in {"owner", "token", "claim_token"}
        }
        _scan(clean, secrets)
        clean_rows.append(clean)
    metadata = b"".join(
        (json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n").encode()
        for row in clean_rows
    )
    size = len(metadata)
    if size > max_bytes:
        raise ValueError("Export exceeds byte cap")
    manifest: dict[str, Any] = {
        "missing": [],
        "omitted": [],
        "limitations": [
            "PNG images are not scanned for secrets; export only trusted synthetic pages."
        ],
    }
    files: dict[str, bytes] = {}
    root_fd = _open_dir(root)
    artifacts_fd: int | None = None
    try:
        if root_fd is not None:
            try:
                artifacts_fd = os.open(
                    "artifacts",
                    os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                    dir_fd=root_fd,
                )
            except FileNotFoundError:
                pass
        for ident in sorted(ids):
            prefix = f"attempts/{ident}"
            refs: set[str] = set()
            present: set[str] = set()
            for row in clean_rows:
                if row["id"] == ident:
                    _references(row, "", refs)

            def walk(
                fd: int,
                parent: str,
                prefix: str = prefix,
                refs: set[str] = refs,
                present: set[str] = present,
            ) -> None:
                nonlocal size
                for name in sorted(os.listdir(fd)):
                    relative = _safe_path(f"{parent}/{name}" if parent else name)
                    info = os.stat(name, dir_fd=fd, follow_symlinks=False)
                    if stat.S_ISDIR(info.st_mode):
                        child = os.open(
                            name,
                            os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                            dir_fd=fd,
                        )
                        try:
                            walk(child, relative)
                        finally:
                            os.close(child)
                    elif stat.S_ISREG(info.st_mode):
                        if not name.endswith((".json", ".jsonl", ".png")):
                            manifest["omitted"].append(f"{prefix}/{relative}")
                            continue
                        file_fd = os.open(
                            name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd
                        )
                        try:
                            actual = os.fstat(file_fd)
                            if (
                                not stat.S_ISREG(actual.st_mode)
                                or actual.st_size > max_bytes - size
                            ):
                                raise ValueError(
                                    "Unsafe file or export exceeds byte cap"
                                )
                            with os.fdopen(file_fd, "rb", closefd=False) as stream:
                                data = stream.read(max_bytes - size + 1)
                        finally:
                            os.close(file_fd)
                        size += len(data)
                        if size > max_bytes:
                            raise ValueError("Export exceeds byte cap")
                        if not name.endswith(".png"):
                            text = data.decode("utf-8")
                            _scan(text, secrets)
                            if name.endswith(".json"):
                                parsed = json.loads(text)
                                _scan(parsed, secrets)
                                _references(parsed, parent, refs)
                            else:
                                for line in text.splitlines():
                                    if line.strip():
                                        parsed = json.loads(line)
                                        _scan(parsed, secrets)
                                        _references(parsed, parent, refs)
                        files[f"{prefix}/{relative}"] = data
                        present.add(relative)
                    else:
                        raise ValueError("Symlink or special file in attempt tree")

            if artifacts_fd is None:
                manifest["missing"].append(prefix)
            else:
                try:
                    attempt_fd = os.open(
                        ident,
                        os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                        dir_fd=artifacts_fd,
                    )
                except FileNotFoundError:
                    manifest["missing"].append(prefix)
                else:
                    try:
                        walk(attempt_fd, "")
                    finally:
                        os.close(attempt_fd)
            manifest["missing"].extend(
                f"{prefix}/{ref}" for ref in sorted(refs - present)
            )
    finally:
        if artifacts_fd is not None:
            os.close(artifacts_fd)
        if root_fd is not None:
            os.close(root_fd)
    manifest["missing"].sort()
    manifest["omitted"].sort()
    manifest_data = (json.dumps(manifest, ensure_ascii=False) + "\n").encode()
    if size + len(manifest_data) > max_bytes:
        raise ValueError("Export exceeds byte cap")
    temporary: list[Path] = []
    published: list[Path] = []
    try:
        for output in outputs:
            fd, name = tempfile.mkstemp(prefix=".export-", dir=output.parent)
            os.close(fd)
            temporary.append(Path(name))
        temporary[0].write_bytes(metadata)
        with tarfile.open(temporary[1], "w:gz") as archive:
            for name, data in [
                ("metadata.jsonl", metadata),
                *sorted(files.items()),
                ("manifest.json", manifest_data),
            ]:
                info = tarfile.TarInfo(_safe_path(name))
                info.size = len(data)
                info.mode = 0o600
                archive.addfile(info, io.BytesIO(data))
        if temporary[1].stat().st_size > max_bytes:
            raise ValueError("Export exceeds byte cap")
        for source, output in zip(temporary, outputs, strict=True):
            os.link(source, output, follow_symlinks=False)
            published.append(output)
    except BaseException:
        for path in published:
            path.unlink(missing_ok=True)
        raise
    finally:
        for path in temporary:
            path.unlink(missing_ok=True)
    return manifest
