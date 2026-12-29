"""Keep evidence in an S3 bucket. Only this file uses the AWS SDK."""

import asyncio
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any, NamedTuple

import boto3  # type: ignore[import-untyped]
from botocore.config import Config  # type: ignore[import-untyped]
from botocore.exceptions import ClientError  # type: ignore[import-untyped]

from rollout_engine.evidence.store import EvidenceStore
from rollout_engine.receipt import Message, State

RECEIPT_NAME = "attempt.json"
# An attempt waits for its last upload, so a bucket out of reach must fail soon.
LIMITS = Config(
    connect_timeout=5, read_timeout=20, retries={"mode": "standard", "max_attempts": 3}
)


class FileVersion(NamedTuple):
    size_bytes: int
    changed_at_ns: int


class S3EvidenceStore(EvidenceStore):
    def __init__(self, s3: Any, bucket: str) -> None:
        self.s3 = s3
        self.bucket = bucket
        self.uploaded_versions: dict[str, FileVersion] = {}

    @classmethod
    def connect(cls, bucket: str) -> "S3EvidenceStore":
        return cls(boto3.client("s3", config=LIMITS), bucket)

    async def save_folder(self, attempt_id: str, folder: Path) -> None:
        # Read the receipt first and send it last. If it says "terminal", everything
        # else had been written before it was read, and has now arrived.
        receipt = (folder / RECEIPT_NAME).read_bytes()
        for file in list_evidence(folder):
            relative_path = file.relative_to(folder).as_posix()
            if relative_path != RECEIPT_NAME:
                await self._upload_if_changed(
                    attempt_key(attempt_id, relative_path), file
                )
        await asyncio.to_thread(
            self.s3.put_object,
            Bucket=self.bucket,
            Key=attempt_key(attempt_id, RECEIPT_NAME),
            Body=receipt,
        )

    async def save_monitor(self, run_name: str, folder: Path) -> None:
        for file in list_evidence(folder):
            relative_path = file.relative_to(folder).as_posix()
            await self._upload_if_changed(f"monitor/{run_name}/{relative_path}", file)

    async def _upload_if_changed(self, key: str, file: Path) -> None:
        try:
            status = file.lstat()
            version = FileVersion(status.st_size, status.st_mtime_ns)
            if self.uploaded_versions.get(key) == version:
                return
            await asyncio.to_thread(self.s3.upload_file, str(file), self.bucket, key)
        except FileNotFoundError:
            return  # it was removed after it was listed
        self.uploaded_versions[key] = version

    async def load_result(self, attempt_id: str) -> Message | None:
        try:
            found = await asyncio.to_thread(
                self.s3.get_object,
                Bucket=self.bucket,
                Key=attempt_key(attempt_id, RECEIPT_NAME),
            )
        except ClientError as error:
            if error.response["Error"]["Code"] == "NoSuchKey":
                return None
            raise
        receipt: Message = json.loads(await asyncio.to_thread(found["Body"].read))
        return receipt if receipt["state"] == State.TERMINAL else None


def attempt_key(attempt_id: str, relative_path: str) -> str:
    return f"attempts/{attempt_id}/{relative_path}"


def list_evidence(folder: Path) -> Iterator[Path]:
    """Links are left out: the agent can make one that points at this machine's files."""
    for parent, _, names in folder.walk():
        for path in (parent / name for name in names):
            is_ordinary = path.is_file() and not path.is_symlink()
            if is_ordinary and not stays_here(path.relative_to(folder)):
                yield path


def stays_here(relative_path: Path) -> bool:
    """Whether a file is only of use to the engine while it runs."""
    parts = relative_path.parts
    if parts[0] == "artifacts":
        return False  # what the agent made is kept, whatever it is called
    return parts[0] == "wheel" or any(
        # A hidden file can hold a password, such as a desktop's.
        part.startswith(".") or part.endswith(".tmp")
        for part in parts
    )
