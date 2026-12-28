import json
import tarfile
from pathlib import Path
from typing import Any

import pytest

from rollout_engine.export import export_attempts
from rollout_engine.queue import Queue

ID = "a" * 32


def row() -> dict[str, Any]:
    return {
        "id": ID,
        "job_id": "job",
        "mode": "visual",
        "artifact_relative": ID,
        "config": {"scenario": "test"},
        "result": {"grade": None, "cost": None},
        "owner": "worker",
        "claim_token": "ownership-secret",
        "token": "queue-ownership-secret",
    }


def outputs(tmp_path: Path) -> tuple[Path, Path, Path]:
    return tmp_path / "runtime", tmp_path / "metadata.jsonl", tmp_path / "export.tar.gz"


def test_round_trip_and_missing_references(tmp_path: Path) -> None:
    root, metadata, archive = outputs(tmp_path)
    attempt = root / "artifacts" / ID
    attempt.mkdir(parents=True)
    (attempt / "summary.json").write_text(
        json.dumps(
            {"initial_observation_id": "obs-0001", "final_observation_id": "obs-0002"}
        )
    )
    (attempt / "obs-0001.png").write_bytes(b"synthetic png")
    (attempt / "execution-ready").touch()
    manifest = export_attempts(root, [row()], metadata, archive)
    saved = json.loads(metadata.read_text())
    assert saved["config"] == {"scenario": "test"}
    assert saved["result"] == {"grade": None, "cost": None}
    assert saved["mode"] == "visual" and saved["job_id"] == "job"
    assert all(key not in saved for key in ("owner", "claim_token", "token"))
    assert manifest["missing"] == [f"attempts/{ID}/obs-0002.png"]
    assert manifest["omitted"] == [f"attempts/{ID}/execution-ready"]
    with tarfile.open(archive, "r:gz") as tar:
        metadata_file = tar.extractfile("metadata.jsonl")
        image_file = tar.extractfile(f"attempts/{ID}/obs-0001.png")
        manifest_file = tar.extractfile("manifest.json")
        assert (
            metadata_file is not None
            and image_file is not None
            and manifest_file is not None
        )
        assert metadata_file.read() == metadata.read_bytes()
        assert image_file.read() == b"synthetic png"
        assert json.load(manifest_file) == manifest


@pytest.mark.parametrize(
    "field,value",
    [
        ("id", "../bad"),
        ("id", "/tmp/bad"),
        ("artifact_relative", "../bad"),
        ("artifact_relative", "/tmp/bad"),
    ],
)
def test_invalid_paths(tmp_path: Path, field: str, value: str) -> None:
    root, metadata, archive = outputs(tmp_path)
    item = row()
    item[field] = value
    with pytest.raises(ValueError):
        export_attempts(root, [item], metadata, archive)
    assert not metadata.exists() and not archive.exists()


@pytest.mark.parametrize("directory", [True, False])
def test_symlinks_rejected(tmp_path: Path, directory: bool) -> None:
    root, metadata, archive = outputs(tmp_path)
    attempt = root / "artifacts" / ID
    attempt.mkdir(parents=True)
    target = tmp_path / "target"
    if directory:
        target.mkdir()
    else:
        target.write_text("{}")
    (attempt / ("nested" if directory else "data.json")).symlink_to(target)
    with pytest.raises((ValueError, OSError)):
        export_attempts(root, [row()], metadata, archive)
    assert not metadata.exists() and not archive.exists()


def test_secrets_and_size_fail_transactionally(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, metadata, archive = outputs(tmp_path)
    attempt = root / "artifacts" / ID
    attempt.mkdir(parents=True)
    monkeypatch.setenv("EXAMPLE_SECRET", "private-example-value")
    item = row()
    item["config"] = {"message": "private-example-value"}
    with pytest.raises(ValueError, match="Credential"):
        export_attempts(root, [item], metadata, archive)
    (attempt / "summary.json").write_text('{"message":"private-example-value"}')
    with pytest.raises(ValueError, match="Credential"):
        export_attempts(root, [row()], metadata, archive)
    (attempt / "summary.json").write_text("{}")
    with pytest.raises(ValueError, match="cap"):
        export_attempts(root, [row()], metadata, archive, max_bytes=16)
    assert not metadata.exists() and not archive.exists()


def test_queue_rows_round_trip(tmp_path: Path) -> None:
    root, metadata, archive = outputs(tmp_path)
    queue = Queue(root)
    task = Path(__file__).resolve().parents[3] / "tasks" / "chatter-post"
    job = queue.submit({"tasks": [str(task)], "agents": [{"kind": "nothing"}]})
    claimed = queue.claim("worker")
    assert claimed is not None
    result = {
        "primary": {"outcome": "completed"},
        "grade": None,
        "cost": None,
        "cleanup": {"status": "complete"},
        "usage": {"prompt_tokens": 12, "completion_tokens": None, "total_tokens": 12},
    }
    assert queue.finish(claimed["id"], claimed["token"], result)
    rows = queue.rows(job)
    attempt = root / "artifacts" / claimed["id"]
    attempt.mkdir(parents=True)
    tokens = {"prompt_token_ids": [1, 2], "reply_token_ids": [3]}
    snapshot = {
        "tables": {"token": ["b" * 64]},
        "usage": result["usage"],
        "record_tokens": True,
        "tokens": tokens,
    }
    (attempt / "snapshot.json").write_text(json.dumps(snapshot))
    (attempt / "trajectory.jsonl").write_text(json.dumps(snapshot) + "\n")
    export_attempts(root, rows, metadata, archive)
    saved = json.loads(metadata.read_text())
    assert saved == {
        key: value
        for key, value in rows[0].items()
        if key not in {"owner", "token", "claim_token"}
    }
    with tarfile.open(archive, "r:gz") as tar:
        member = tar.extractfile(f"attempts/{claimed['id']}/snapshot.json")
        assert member is not None and json.load(member) == snapshot
        member = tar.extractfile("metadata.jsonl")
        assert member is not None and json.loads(member.read()) == saved


@pytest.mark.parametrize("extension", ["json", "jsonl"])
@pytest.mark.parametrize(
    "data",
    [
        '{"password":"value"}',
        r'{"pa\u0073sword":"value"}',
        r'{"message":"private\u002dexample\u002dvalue"}',
        r'{"message":"Bearer\u0020abc123"}',
        '{"prompt_tokens":"secret"}',
        '{"prompt_token_ids":["secret"]}',
        '{"total_tokens":true}',
        '{"token":"' + "b" * 64 + '"}',
        '{"tables":{"token":["not-a-digest"]}}',
        '{"tables":{"token":["' + "b" * 64 + '","raw-token"]}}',
    ],
)
def test_artifact_credentials_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, extension: str, data: str
) -> None:
    root, metadata, archive = outputs(tmp_path)
    attempt = root / "artifacts" / ID
    attempt.mkdir(parents=True)
    monkeypatch.setenv("EXAMPLE_SECRET", "private-example-value")
    (attempt / f"evidence.{extension}").write_text(data + "\n")
    with pytest.raises(ValueError, match="Credential"):
        export_attempts(root, [row()], metadata, archive)
    assert not metadata.exists() and not archive.exists()


def test_missing_root_and_existing_output(tmp_path: Path) -> None:
    root, metadata, archive = outputs(tmp_path)
    manifest = export_attempts(root, [row()], metadata, archive)
    assert manifest["missing"] == [f"attempts/{ID}"]
    with pytest.raises(FileExistsError):
        export_attempts(root, [row()], metadata, archive)


def test_rejects_unsafe_reference(tmp_path: Path) -> None:
    root, metadata, archive = outputs(tmp_path)
    attempt = root / "artifacts" / ID
    attempt.mkdir(parents=True)
    (attempt / "summary.json").write_text('{"image":"/tmp/image.png"}')
    with pytest.raises(ValueError):
        export_attempts(root, [row()], metadata, archive)
