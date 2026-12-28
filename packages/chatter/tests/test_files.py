"""Upload, share-on-send, access, download, delete and list."""

import socket
import threading
import time
from collections.abc import Iterator
from typing import Any

import pytest
import uvicorn
from chatter_client import json_reply
from fastapi.testclient import TestClient
from slack_sdk import WebClient

from chatter.ui import create_ui_app
from chatter.world import drop_world, fresh_world

PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c6360f8cf00000301010018dd8db00000000049454e44ae426082"
)


def auth(user: str) -> dict[str, str]:
    return {"Authorization": f"Bearer xoxp-{user}"}


@pytest.fixture
def ui(world_url: str) -> Iterator[TestClient]:
    with TestClient(create_ui_app(world_url)) as client:
        yield client


def call(client: TestClient, user: str, method: str, **kwargs: Any) -> dict[str, Any]:
    return json_reply(client.post(f"/api/{method}", headers=auth(user), **kwargs))


def upload(
    client: TestClient, user: str, name: str, data: bytes, mime: str, **form: str
) -> dict[str, Any]:
    body = call(
        client, user, "files.upload", files={"file": (name, data, mime)}, data=form
    )
    assert body["ok"], body
    file: dict[str, Any] = body["file"]
    return file


def send(
    client: TestClient,
    user: str,
    channel: str,
    ids: list[str],
    text: str = "",
    thread: str = "",
) -> dict[str, Any]:
    draft = client.get(
        "/ui/draft",
        params={"channel": channel, "thread_ts": thread},
        headers=auth(user),
    ).json()["draft"]
    if text:
        draft = client.post(
            "/ui/draft",
            headers=auth(user),
            json={
                "channel": channel,
                "thread_ts": thread,
                "text": text,
                "revision": draft["revision"],
            },
        ).json()["draft"]
    return json_reply(
        client.post(
            "/ui/draft-send",
            headers=auth(user),
            json={
                "channel": channel,
                "thread_ts": thread,
                "text": text,
                "revision": draft["revision"],
                "file_ids": ids,
            },
        )
    )


def test_pending_upload_send_render_and_access(ui: TestClient, world_url: str) -> None:
    image = upload(ui, "ana", "chart.png", PNG, "image/png")
    note = upload(ui, "ana", "notes.txt", b"hello\nworld\n", "text/plain")
    assert image["mimetype"] == "image/png" and image["filetype"] == "png"
    assert image["thumb_360"] == image["url_private"]
    assert (
        note["size"] == 12
        and note["pretty_type"] == "Plain Text"
        and "thumb_360" not in note
    )
    # Pending: only the uploader sees it; nobody lists it; no message exists.
    assert (
        call(ui, "ben", "files.info", data={"file": image["id"]})["error"]
        == "file_not_found"
    )
    assert call(ui, "ana", "files.info", data={"file": image["id"]})["ok"]
    assert call(ui, "ana", "files.list")["files"] == []
    before = call(ui, "ana", "conversations.history", data={"channel": "C0000GEN"})[
        "messages"
    ]

    sent = send(ui, "ana", "C0000GEN", [image["id"], note["id"]], text="two files")
    assert sent["ok"], sent
    assert sent["draft"]["text"] == ""
    assert [f["id"] for f in sent["message"]["files"]] == [image["id"], note["id"]]
    history = call(ui, "ben", "conversations.history", data={"channel": "C0000GEN"})[
        "messages"
    ]
    assert len(history) == len(before) + 1
    top = history[0]
    assert top["text"] == "two files" and top["upload"] is True
    assert top["files"][0]["shares"]["public"]["C0000GEN"][0]["ts"] == top["ts"]
    assert top["files"][0]["channels"] == ["C0000GEN"]
    # Reuse of a shared file is rejected.
    assert send(ui, "ana", "C0000GEN", [image["id"]])["error"] == "already_shared"

    # Download returns exact bytes for members; rejects others.
    url = f"/files-pri/{image['id']}/chart.png"
    got = ui.get(url, headers=auth("ben"))
    assert (
        got.status_code == 200
        and got.content == PNG
        and got.headers["content-type"] == "image/png"
    )
    dl = ui.get(f"/files-pri/{note['id']}/download/notes.txt", headers=auth("ben"))
    assert dl.content == b"hello\nworld\n" and dl.headers[
        "content-disposition"
    ].startswith("attachment")
    assert ui.get(url).status_code == 401
    assert ui.get(url, headers=auth("bad")).status_code == 401

    # Private channel: non-member gets nothing anywhere.
    secret = upload(ui, "dia", "plan.txt", b"q4", "text/plain")
    assert send(ui, "dia", "C0000LDS", [secret["id"]])["ok"]
    assert (
        ui.get(f"/files-pri/{secret['id']}/plan.txt", headers=auth("ben")).status_code
        == 404
    )
    assert (
        ui.get(f"/files-pri/{secret['id']}/plan.txt", headers=auth("ana")).content
        == b"q4"
    )
    assert (
        call(ui, "ben", "files.info", data={"file": secret["id"]})["error"]
        == "file_not_found"
    )
    assert secret["id"] not in [f["id"] for f in call(ui, "ben", "files.list")["files"]]
    shared = call(ui, "ana", "files.info", data={"file": secret["id"]})["file"]
    assert shared["groups"] == ["C0000LDS"] and not shared["is_public"]

    # Another world cannot see this world's files.
    other = fresh_world(prune_templates=False)
    try:
        with TestClient(create_ui_app(other)) as foreign:
            assert foreign.get(url, headers=auth("ben")).status_code == 404
            assert (
                call(foreign, "ana", "files.info", data={"file": image["id"]})["error"]
                == "file_not_found"
            )
    finally:
        drop_world(other)


def test_files_only_message_dm_and_thread(ui: TestClient) -> None:
    dm = call(ui, "ana", "conversations.open", data={"users": "U0000BEN"})["channel"][
        "id"
    ]
    one = upload(ui, "ana", "a.txt", b"a", "text/plain")
    sent = send(ui, "ana", dm, [one["id"]])
    assert sent["ok"] and sent["message"]["text"] == ""
    assert call(ui, "ben", "files.info", data={"file": one["id"]})["file"]["ims"] == [
        dm
    ]
    assert (
        call(ui, "cho", "files.info", data={"file": one["id"]})["error"]
        == "file_not_found"
    )

    parent = "1793444400.000200"
    reply = upload(ui, "ben", "r.txt", b"r", "text/plain")
    assert send(ui, "ben", "C0000GEN", [reply["id"]], thread=parent)["ok"]
    replies = call(
        ui, "cho", "conversations.replies", data={"channel": "C0000GEN", "ts": parent}
    )
    assert replies["messages"][-1]["files"][0]["id"] == reply["id"]
    info = call(ui, "cho", "files.info", data={"file": reply["id"]})["file"]
    assert info["shares"]["public"]["C0000GEN"][0]["thread_ts"] == parent
    # Nonmembers of the target cannot share into it; ownership is enforced.
    other = upload(ui, "cho", "x.txt", b"x", "text/plain")
    raw = ui.post(
        "/ui/draft-send",
        headers=auth("cho"),
        json={
            "channel": "C0000ENG",
            "text": "",
            "revision": 0,
            "file_ids": [other["id"]],
        },
    ).json()
    assert raw["error"] == "not_in_channel"
    assert send(ui, "ana", "C0000GEN", [other["id"]])["error"] == "file_not_found"


def test_delete_list_and_public_upload(ui: TestClient) -> None:
    first = upload(
        ui,
        "ana",
        "old.txt",
        b"1",
        "text/plain",
        channels="C0000GEN",
        initial_comment="first",
    )
    assert first["shares"]["public"]["C0000GEN"]
    second = upload(ui, "ben", "pic.png", PNG, "image/png", channels="C0000GEN")
    third = upload(ui, "ana", "eng.txt", b"3", "text/plain", channels="C0000ENG")
    listed = call(ui, "ana", "files.list")
    assert [f["id"] for f in listed["files"]] == [
        third["id"],
        second["id"],
        first["id"],
    ]
    assert listed["paging"] == {"count": 100, "total": 3, "page": 1, "pages": 1}
    assert [f["id"] for f in call(ui, "cho", "files.list")["files"]] == [
        second["id"],
        first["id"],
    ]
    assert [
        f["id"]
        for f in call(ui, "ana", "files.list", data={"channel": "C0000ENG"})["files"]
    ] == [third["id"]]
    assert [
        f["id"]
        for f in call(ui, "ana", "files.list", data={"types": "images"})["files"]
    ] == [second["id"]]
    assert [
        f["id"]
        for f in call(ui, "ana", "files.list", data={"user": "U0000BEN"})["files"]
    ] == [second["id"]]
    page = call(ui, "ana", "files.list", data={"count": 2, "page": 2})
    assert [f["id"] for f in page["files"]] == [first["id"]] and page["paging"][
        "pages"
    ] == 2
    message = call(
        ui, "ana", "conversations.history", data={"channel": "C0000GEN", "limit": 2}
    )["messages"][1]
    assert message["text"] == "first" and message["files"][0]["id"] == first["id"]

    assert (
        call(ui, "ana", "files.delete", data={"file": second["id"]})["error"]
        == "cant_delete_file"
    )
    assert call(ui, "ana", "files.delete", data={"file": first["id"]}) == {"ok": True}
    assert (
        call(ui, "ana", "files.info", data={"file": first["id"]})["error"]
        == "file_deleted"
    )
    assert (
        call(ui, "ana", "files.delete", data={"file": first["id"]})["error"]
        == "file_deleted"
    )
    assert (
        ui.get(f"/files-pri/{first['id']}/old.txt", headers=auth("ana")).status_code
        == 404
    )
    message = call(
        ui, "ben", "conversations.history", data={"channel": "C0000GEN", "limit": 2}
    )["messages"][1]
    assert (
        message["files"] == [{"id": first["id"], "mode": "tombstone"}]
        and message["text"] == "first"
    )
    assert first["id"] not in [f["id"] for f in call(ui, "ana", "files.list")["files"]]
    # Removing a pending chip leaves nothing behind.
    pending = upload(ui, "ana", "draft.txt", b"d", "text/plain")
    assert call(ui, "ana", "files.delete", data={"file": pending["id"]})["ok"]
    assert send(ui, "ana", "C0000GEN", [pending["id"]])["error"] == "file_deleted"
    # Deleting the sharing message deletes its files.
    ts = call(
        ui, "ana", "conversations.history", data={"channel": "C0000ENG", "limit": 1}
    )["messages"][0]["ts"]
    assert call(ui, "ana", "chat.delete", data={"channel": "C0000ENG", "ts": ts})["ok"]
    assert (
        call(ui, "ana", "files.info", data={"file": third["id"]})["error"]
        == "file_deleted"
    )
    assert (
        call(ui, "ana", "files.upload", data={"channels": "C0000GEN"})["error"]
        == "no_file_data"
    )
    text = call(
        ui,
        "ana",
        "files.upload",
        data={"content": "snippet", "filename": "s.txt", "channels": "C0000RND"},
    )
    assert text["ok"] is False and text["error"] == "not_in_channel"


@pytest.fixture
def server(world_url: str) -> Iterator[str]:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    url = f"http://127.0.0.1:{sock.getsockname()[1]}"
    srv = uvicorn.Server(
        uvicorn.Config(create_ui_app(world_url), log_level="warning", ws="none")
    )
    thread = threading.Thread(target=srv.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    deadline = time.monotonic() + 5
    while not srv.started:
        assert thread.is_alive() and time.monotonic() < deadline
        time.sleep(0.01)
    try:
        yield url
    finally:
        srv.should_exit = True
        thread.join(5)
        sock.close()


def test_sdk_files_upload_v2(server: str) -> None:
    client = WebClient(token="xoxp-ben", base_url=f"{server}/api/")
    result = client.files_upload_v2(
        channel="C0000GEN",
        content="report body",
        filename="report.txt",
        title="Report",
        initial_comment="see attached",
    )
    file = result["file"]
    assert file["title"] == "Report" and file["size"] == 11
    assert file["url_private"].startswith(server)
    history = client.conversations_history(channel="C0000GEN", limit=1)["messages"][0]
    assert history["text"] == "see attached" and history["files"][0]["id"] == file["id"]
    import urllib.request

    request = urllib.request.Request(
        file["url_private_download"], headers={"Authorization": "Bearer xoxp-cho"}
    )
    with urllib.request.urlopen(request) as response:
        assert response.read() == b"report body"
    assert client.files_info(file=file["id"])["file"]["name"] == "report.txt"
    assert [f["id"] for f in client.files_list()["files"]] == [file["id"]]
    client.files_delete(file=file["id"])
    assert client.files_list()["files"] == []
