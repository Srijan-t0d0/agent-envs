"""Sends a file that a run wrote, in a way that a browser cannot run it."""

from pathlib import Path

from fastapi.responses import FileResponse

from dashboard.files import DOWNLOAD_MEDIA_TYPE, safe_media_type
from dashboard.response_security import RUN_FILE_CONTENT_POLICY


def respond_with_run_file(file: Path) -> FileResponse:
    media_type = safe_media_type(file)
    return FileResponse(
        file,
        media_type=media_type,
        filename=file.name,
        content_disposition_type="attachment"
        if media_type == DOWNLOAD_MEDIA_TYPE
        else "inline",
        headers={"Content-Security-Policy": RUN_FILE_CONTENT_POLICY},
    )
