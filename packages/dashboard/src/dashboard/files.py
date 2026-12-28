"""Safe access to the files a run wrote. Their names and contents are untrusted."""

import json
from pathlib import Path, PurePosixPath
from typing import Any

IMAGE_MEDIA_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}
TEXT_MEDIA_TYPE = "text/plain; charset=utf-8"
TEXT_SUFFIXES = {
    ".json", ".jsonl", ".log", ".md", ".nft", ".patch", ".py", ".sh", ".toml",
    ".txt", ".yaml", ".yml",
}  # fmt: skip
DOWNLOAD_MEDIA_TYPE = "application/octet-stream"
MAX_LISTED_FILES = 200


def find_file_inside(folder: Path, relative_path: str) -> Path | None:
    """The regular file at relative_path inside folder, or None.

    Any symlink below the folder is refused, even one that stays inside it.
    """
    path = PurePosixPath(relative_path)
    if "\0" in relative_path or path.is_absolute():
        return None
    if any(part.startswith(".") for part in path.parts):  # "..", and hidden files
        return None
    expected_path = folder.resolve().joinpath(*path.parts)
    try:
        real_path = expected_path.resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    return real_path if real_path == expected_path and real_path.is_file() else None


def list_subfolders(folder: Path) -> list[Path]:
    if not folder.is_dir():
        return []
    return sorted(
        child for child in folder.iterdir() if child.is_dir() and not child.is_symlink()
    )


def list_files_except_images(folder: Path) -> list[str]:
    """Paths relative to folder, in order, up to MAX_LISTED_FILES."""
    relative_paths: list[str] = []
    for parent, subfolder_names, file_names in folder.walk():
        subfolder_names.sort()
        for file_name in sorted(file_names):
            path = parent / file_name
            is_hidden = file_name.startswith(".")  # such as a desktop's VNC password
            if (
                is_hidden
                or path.suffix.lower() in IMAGE_MEDIA_TYPES
                or path.is_symlink()
            ):
                continue
            relative_paths.append(path.relative_to(folder).as_posix())
            if len(relative_paths) == MAX_LISTED_FILES:
                return relative_paths
    return relative_paths


def last_write_time(folder: Path) -> float:
    """When anything in the folder last changed, in seconds since the epoch."""
    latest_time = 0.0
    for parent, _, file_names in folder.walk():
        for path in (parent, *(parent / file_name for file_name in file_names)):
            try:
                latest_time = max(latest_time, path.lstat().st_mtime)
            except OSError:  # removed while we were looking
                continue
    return latest_time


def read_json_object(path: Path) -> dict[str, Any] | None:
    """None when the file is missing, half written or not a JSON object."""
    try:
        document = json.loads(path.read_bytes())
    except (OSError, ValueError):
        return None
    return document if isinstance(document, dict) else None


def read_json_lines(path: Path) -> list[dict[str, Any]]:
    """The JSON objects in a file with one per line; the last may be half written."""
    try:
        lines = path.read_bytes().splitlines()
    except OSError:
        return []
    documents = []
    for line in lines:
        try:
            document = json.loads(line)
        except ValueError:
            continue
        if isinstance(document, dict):
            documents.append(document)
    return documents


def safe_media_type(path: Path) -> str:
    """Images and plain text only; nothing a browser would run or render as a page."""
    suffix = path.suffix.lower()
    if suffix in TEXT_SUFFIXES:
        return TEXT_MEDIA_TYPE
    return IMAGE_MEDIA_TYPES.get(suffix, DOWNLOAD_MEDIA_TYPE)
