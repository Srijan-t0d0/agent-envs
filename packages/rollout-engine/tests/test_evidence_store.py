"""Whoever reads the bucket must be able to trust a receipt that says "terminal"."""

import asyncio
import io
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from botocore.exceptions import ClientError  # type: ignore[import-untyped]

from rollout_engine.evidence.s3_store import S3EvidenceStore
from rollout_engine.evidence.upload import folder_kept_uploaded

ATTEMPT = "attempts/one"


class FakeS3:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}
        self.uploads: list[str] = []
        self.before_upload: Callable[[str], None] = lambda key: None

    def upload_file(self, path: str, bucket: str, key: str) -> None:
        self.before_upload(key)
        self.objects[key] = Path(path).read_bytes()
        self.uploads.append(key)

    def put_object(self, *, Bucket: str, Key: str, Body: bytes) -> None:
        self.objects[Key] = Body

    def get_object(self, *, Bucket: str, Key: str) -> dict[str, Any]:
        if Key not in self.objects:
            raise ClientError({"Error": {"Code": "NoSuchKey"}}, "GetObject")
        return {"Body": io.BytesIO(self.objects[Key])}


def write_receipt(folder: Path, state: str) -> None:
    (folder / "attempt.json").write_text(json.dumps({"state": state, "grade": True}))


def test_an_attempt_that_ends_during_an_upload_is_not_yet_finished(
    tmp_path: Path,
) -> None:
    write_receipt(tmp_path, "verification")
    (tmp_path / "progress.jsonl").write_text("start\n")
    s3 = FakeS3()
    store = S3EvidenceStore(s3, "evidence")

    def end_attempt(key: str) -> None:
        # This file is written too late to be in the upload that is going on.
        (tmp_path / "verifier.txt").write_text("1")
        write_receipt(tmp_path, "terminal")

    s3.before_upload = end_attempt
    asyncio.run(store.save_folder("one", tmp_path))
    assert f"{ATTEMPT}/verifier.txt" not in s3.objects
    assert asyncio.run(store.load_result("one")) is None

    s3.before_upload = lambda key: None
    asyncio.run(store.save_folder("one", tmp_path))
    assert s3.objects[f"{ATTEMPT}/verifier.txt"] == b"1"
    assert asyncio.run(store.load_result("one")) == {"state": "terminal", "grade": True}
    assert s3.uploads.count(f"{ATTEMPT}/progress.jsonl") == 1  # it did not change


def test_an_attempt_nobody_saved_has_no_result() -> None:
    assert asyncio.run(S3EvidenceStore(FakeS3(), "b").load_result("one")) is None


def test_the_monitor_has_a_place_of_its_own(tmp_path: Path) -> None:
    (tmp_path / "samples.jsonl").write_text("{}\n")
    s3 = FakeS3()
    asyncio.run(S3EvidenceStore(s3, "evidence").save_monitor("run", tmp_path))
    assert s3.objects == {"monitor/run/samples.jsonl": b"{}\n"}


def test_links_and_our_own_leftovers_stay_here(tmp_path: Path) -> None:
    folder = tmp_path / "attempt"
    for name in ("wheel/harness.whl", "agent/.password", "agent/outcome.tmp"):
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text("ours")
    (folder / "artifacts/main/wheel").mkdir(parents=True)
    (folder / "artifacts/main/wheel/.hidden").write_text("the agent's")
    (tmp_path / "secret").write_text("this machine's")
    (folder / "artifacts/main/link").symlink_to(tmp_path / "secret")
    (folder / "artifacts/main/folder").symlink_to(tmp_path)
    write_receipt(folder, "terminal")
    s3 = FakeS3()
    asyncio.run(S3EvidenceStore(s3, "evidence").save_folder("one", folder))
    assert sorted(s3.objects) == [
        f"{ATTEMPT}/artifacts/main/wheel/.hidden",
        f"{ATTEMPT}/attempt.json",
    ]


@pytest.mark.parametrize("is_healed", [True, False])
def test_only_a_last_upload_that_fails_is_reported(
    tmp_path: Path, is_healed: bool
) -> None:
    write_receipt(tmp_path, "terminal")
    (tmp_path / "progress.jsonl").write_text("start\n")
    s3 = FakeS3()
    reported: list[Exception] = []

    def fail(key: str) -> None:
        raise ConnectionError

    async def run() -> None:
        store = S3EvidenceStore(s3, "evidence")
        async with folder_kept_uploaded(store, "one", tmp_path, reported.append):
            s3.before_upload = fail
            await asyncio.sleep(0.1)
            if is_healed:
                s3.before_upload = lambda key: None

    asyncio.run(run())
    assert len(reported) == (0 if is_healed else 1)
    # A receipt never arrives before the files it speaks for.
    assert (f"{ATTEMPT}/attempt.json" in s3.objects) is is_healed
