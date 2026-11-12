"""Own a disposable Chatter world and expose independent SQL snapshots to tests."""

import asyncio
import hashlib
import json
import os
import signal
import sys
from typing import Any

from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool
from sqlmodel import Session, SQLModel, col
from sqlmodel import select as model_select

from chatter.dev import configured_port
from chatter.models import (
    Channel,
    ComposeDraft,
    Draft,
    Emoji,
    Member,
    Message,
    Reaction,
    User,
)
from chatter.world import drop_world, fresh_world

SECRET = "Secret project pineapple must not leak"


def add_private_channel(url: str) -> None:
    engine = create_engine(url, poolclass=NullPool)
    try:
        with Session(engine) as session:
            # Default picker fixtures cover real-name fallback for blank display names.
            for user in session.scalars(select(User)).all():
                user.display_name = ""
                session.add(user)
            session.add(
                Channel(
                    id="CSECRET",
                    name="secret-pineapple",
                    is_private=True,
                    created=1790859600,
                    creator="U0000BEN",
                )
            )
            session.flush()
            session.add(Member(channel_id="CSECRET", user_id="U0000BEN"))
            session.add(
                Message(
                    channel_id="CSECRET",
                    ts=1793446800000400,
                    user_id="U0000BEN",
                    text=SECRET,
                )
            )
            session.commit()
    finally:
        engine.dispose()


def add_history(url: str, count: int = 105) -> None:
    engine = create_engine(url, poolclass=NullPool)
    try:
        with Session(engine) as session:
            session.add_all(
                [
                    Message(
                        channel_id="C0000GEN",
                        ts=1793448000000000 + index,
                        user_id="U0000ANA",
                        text=f"History fixture {index:03}",
                    )
                    for index in range(count)
                ]
            )
            session.commit()
    finally:
        engine.dispose()


def add_replies(url: str, parent: int, count: int) -> None:
    engine = create_engine(url, poolclass=NullPool)
    try:
        with Session(engine) as session:
            session.add_all(
                Message(
                    channel_id="C0000GEN",
                    ts=1793449000000000 + index,
                    user_id="U0000ANA",
                    text=f"Thread fixture {index:03}",
                    thread_ts=parent,
                )
                for index in range(count)
            )
            session.commit()
    finally:
        engine.dispose()


def snapshot(url: str) -> dict[str, Any]:
    engine = create_engine(url, poolclass=NullPool)
    try:
        result: dict[str, Any] = {}
        with engine.connect() as connection:
            for name in inspect(connection).get_table_names():
                table = SQLModel.metadata.tables[name]
                rows = [dict(row._mapping) for row in connection.execute(select(table))]
                rows.sort(key=lambda row: json.dumps(row, sort_keys=True))
                if name == "message":
                    result[name] = rows
                else:
                    payload = json.dumps(rows, sort_keys=True).encode()
                    result[name] = hashlib.sha256(payload).hexdigest()
        return result
    finally:
        engine.dispose()


def exists(url: str) -> bool:
    target = make_url(url)
    admin = make_url(
        os.environ.get(
            "CHATTER_ADMIN_URL",
            "postgresql://postgres:chatter@127.0.0.1:55432/postgres",
        )
    )
    engine = create_engine(target.set(database=admin.database), poolclass=NullPool)
    try:
        with engine.connect() as connection:
            return bool(
                connection.execute(
                    text("SELECT 1 FROM pg_database WHERE datname = :name"),
                    {"name": target.database},
                ).scalar_one_or_none()
            )
    finally:
        engine.dispose()


def serve() -> None:
    def stop_during_startup(_signum: int, _frame: Any) -> None:
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, stop_during_startup)
    import uvicorn

    from chatter.ui import create_ui_app

    url = fresh_world()
    try:
        add_private_channel(url)
        app = create_ui_app(url)

        async def run_server() -> None:
            server = uvicorn.Server(
                uvicorn.Config(
                    app,
                    host="127.0.0.1",
                    port=configured_port("backend_port"),
                    log_level="critical",
                    access_log=False,
                )
            )
            task = asyncio.create_task(server.serve())
            while not server.started:
                if task.done():
                    await task
                    raise RuntimeError("Server stopped during startup")
                await asyncio.sleep(0.01)
            print(json.dumps({"url": url}), flush=True)
            await task

        asyncio.run(run_server())
    finally:
        drop_world(url)


def main() -> None:
    command = sys.argv[1]
    if command == "serve":
        serve()
        return
    url = os.environ["CHATTER_WORLD_URL"]
    if command == "compose-draft-rows":
        engine = create_engine(url, poolclass=NullPool)
        try:
            with Session(engine) as session:
                rows = session.exec(
                    model_select(ComposeDraft).order_by(ComposeDraft.id)
                ).all()
                print(json.dumps([row.model_dump() for row in rows]))
        finally:
            engine.dispose()
    elif command == "draft-rows":
        engine = create_engine(url, poolclass=NullPool)
        try:
            with Session(engine) as session:
                rows = session.exec(
                    model_select(Draft).order_by(Draft.channel_id, Draft.thread_ts)
                ).all()
                print(json.dumps([row.model_dump() for row in rows]))
        finally:
            engine.dispose()
    elif command == "profile-fixture":
        engine = create_engine(url, poolclass=NullPool)
        try:
            with Session(engine) as session:
                user = session.get(User, "U0000BEN")
                assert user is not None
                user.title = "Engineer"
                user.email = "ben@example.test"
                user.phone = "555-0100"
                user.status_text = "Focused"
                user.status_emoji = ":computer:"
                user.tz_offset = 19800
                user.tz_label = "India Standard Time"
                session.add(user)
                session.commit()
        finally:
            engine.dispose()
    elif command == "directory-roles-fixture":
        engine = create_engine(url, poolclass=NullPool)
        try:
            with Session(engine) as session:
                ana = session.get(User, "U0000ANA")
                ben = session.get(User, "U0000BEN")
                cho = session.get(User, "U0000CHO")
                dia = session.get(User, "U0000DIA")
                assert ana and ben and cho and dia
                ana.is_owner = True
                ben.is_admin = True
                cho.is_restricted = True
                dia.is_invited_user = True
                session.add_all(
                    [
                        ana,
                        ben,
                        cho,
                        dia,
                        User(
                            id="UDELETED",
                            name="former",
                            real_name="Former User",
                            deleted=True,
                        ),
                        User(id="UREGULAR", name="regular", real_name="Regular User"),
                    ]
                )
                session.commit()
        finally:
            engine.dispose()
    elif command == "display-name-fixture":
        engine = create_engine(url, poolclass=NullPool)
        try:
            with Session(engine) as session:
                user = session.get(User, "U0000BEN")
                assert user is not None
                user.display_name = "Tangerine Voyager"
                session.add(user)
                session.commit()
        finally:
            engine.dispose()
    elif command == "profile-group-fixtures":
        engine = create_engine(url, poolclass=NullPool)
        try:
            with Session(engine) as session:
                for channel_id, members in (
                    ("GOUTSIDER", ("U0000BEN", "U0000CHO", "U0000DIA")),
                    ("GNOBEN", ("U0000ANA", "U0000CHO", "U0000DIA")),
                ):
                    session.add(
                        Channel(
                            id=channel_id,
                            name=channel_id,
                            kind="mpim",
                            is_private=True,
                            created=1790859600,
                            creator=members[0],
                        )
                    )
                    session.flush()
                    session.add_all(
                        Member(channel_id=channel_id, user_id=member)
                        for member in members
                    )
                    session.add(
                        Message(
                            channel_id=channel_id,
                            ts=1793446800000400,
                            user_id=members[0],
                            text=f"Private fixture {channel_id}",
                        )
                    )
                session.commit()
        finally:
            engine.dispose()
    elif command == "history":
        add_history(url, int(sys.argv[2]) if len(sys.argv) > 2 else 105)
    elif command == "replies":
        add_replies(url, int(sys.argv[2]), int(sys.argv[3]))
    elif command == "add-emoji":
        engine = create_engine(url, poolclass=NullPool)
        try:
            with Session(engine) as session:
                session.add(Emoji(name=sys.argv[2]))
                session.commit()
        finally:
            engine.dispose()
    elif command == "member-rows":
        engine = create_engine(url, poolclass=NullPool)
        try:
            with Session(engine) as session:
                print(
                    json.dumps(
                        [
                            row.model_dump()
                            for row in session.scalars(select(Member)).all()
                        ]
                    )
                )
        finally:
            engine.dispose()
    elif command == "reaction-rows":
        engine = create_engine(url, poolclass=NullPool)
        try:
            with Session(engine) as session:
                print(
                    json.dumps(
                        [
                            row.model_dump()
                            for row in session.scalars(
                                select(Reaction).order_by(col(Reaction.id))
                            ).all()
                        ]
                    )
                )
        finally:
            engine.dispose()
    elif command == "sdk-add-reaction":
        from slack_sdk import WebClient

        client = WebClient(
            token="xoxp-ben",
            base_url=f"http://127.0.0.1:{configured_port('backend_port')}/api/",
            retry_handlers=[],
        )
        print(
            json.dumps(
                {
                    "ok": client.reactions_add(
                        channel="C0000GEN", timestamp=sys.argv[2], name=sys.argv[3]
                    )["ok"]
                }
            )
        )
    elif command == "sdk-replies":
        from slack_sdk import WebClient

        client = WebClient(
            token="xoxp-ana",
            base_url=f"http://127.0.0.1:{configured_port('backend_port')}/api/",
        )
        pages = []
        for page in client.conversations_replies(
            channel="C0000GEN", ts=sys.argv[2], limit=100
        ):
            messages = page["messages"]
            assert isinstance(messages, list)
            pages.append(list(messages))
        print(json.dumps(pages))
    elif command == "sdk-history":
        from slack_sdk import WebClient

        client = WebClient(
            token="xoxp-ana",
            base_url=f"http://127.0.0.1:{configured_port('backend_port')}/api/",
        )
        pages = []
        for page in client.conversations_history(channel="C0000GEN", limit=100):
            messages = page["messages"]
            assert isinstance(messages, list)
            pages.append([message["ts"] for message in messages])
        print(json.dumps(pages))
    elif command == "snapshot":
        print(json.dumps(snapshot(url), sort_keys=True))
    elif command == "exists":
        print(json.dumps(exists(url)))
    elif command == "drop":
        drop_world(url)
    else:
        raise ValueError("Unknown world command")


if __name__ == "__main__":
    main()
