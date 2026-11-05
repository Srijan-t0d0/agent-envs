"""Seeded Postgres template creation and isolated database lifecycle."""

import hashlib
import os
import re
from pathlib import Path
from uuid import uuid4

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.pool import NullPool
from sqlmodel import Session, SQLModel

from chatter import seed
from chatter.models import Channel, Member, Message, Reaction, Token, User, WorldMeta
from chatter.wire import ts_key

__all__ = [
    "Channel",
    "Member",
    "Message",
    "Reaction",
    "Token",
    "User",
    "WorldMeta",
    "drop_world",
    "fresh_world",
]

_ADMIN_DEFAULT = "postgresql://postgres:chatter@127.0.0.1:55432/postgres"
_LOCK_ID = 0x43484154544552
_WORLD_NAME = re.compile(r"chatter_world_[0-9a-f]{32}")


def _admin_url() -> URL:
    url = make_url(os.environ.get("CHATTER_ADMIN_URL", _ADMIN_DEFAULT))
    if url.get_backend_name() != "postgresql":
        raise ValueError("CHATTER_ADMIN_URL must use PostgreSQL")
    return url.set(drivername="postgresql+psycopg")


def _timestamp(value: str) -> int:
    seconds, micros = ts_key(value)
    return seconds * 1_000_000 + micros


def _seed_database(url: URL) -> None:
    engine = create_engine(url, poolclass=NullPool)
    try:
        SQLModel.metadata.create_all(engine)
        with Session(engine) as session:
            for user_id, name, real_name, is_bot in seed.USERS:
                session.add(
                    User(id=user_id, name=name, real_name=real_name, is_bot=is_bot)
                )
            session.flush()
            for channel_id, name, private, archived, created, creator in seed.CHANNELS:
                session.add(
                    Channel(
                        id=channel_id,
                        name=name,
                        is_private=private,
                        is_archived=archived,
                        created=created,
                        creator=creator,
                    )
                )
            for token, user_id in seed.TOKENS.items():
                session.add(Token(token=token, user_id=user_id))
            session.flush()
            for channel_id, users in seed.MEMBERS.items():
                for user_id in users:
                    session.add(Member(channel_id=channel_id, user_id=user_id))
            # Flush parents before replies so the composite parent key is present.
            for replies in (False, True):
                for channel_id, ts, user_id, body, parent in seed.MESSAGES:
                    if (parent is not None) == replies:
                        session.add(
                            Message(
                                channel_id=channel_id,
                                ts=_timestamp(ts),
                                user_id=user_id,
                                text=body,
                                thread_ts=None
                                if parent is None
                                else _timestamp(parent),
                            )
                        )
                session.flush()
            for channel_id, ts, name, user_id in seed.REACTIONS:
                session.add(
                    Reaction(
                        channel_id=channel_id,
                        message_ts=_timestamp(ts),
                        name=name,
                        user_id=user_id,
                    )
                )
                session.flush()
            session.add(WorldMeta(key="clock_us", value=str(seed.CLOCK_US)))
            session.commit()
    finally:
        engine.dispose()


def fresh_world() -> str:
    """Clone a committed, content-addressed seed template; return a psycopg URL."""
    fingerprint = hashlib.sha256(
        b"\0".join(
            Path(__file__).with_name(name).read_bytes()
            for name in ("world.py", "models.py", "seed.py")
        )
    ).hexdigest()[:32]
    template = f"chatter_template_{fingerprint}"
    database = f"chatter_world_{uuid4().hex}"
    admin_url = _admin_url()
    engine = create_engine(admin_url, isolation_level="AUTOCOMMIT", poolclass=NullPool)
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT pg_advisory_lock(:key)"), {"key": _LOCK_ID})
            try:
                ready = connection.execute(
                    text("SELECT datistemplate FROM pg_database WHERE datname = :name"),
                    {"name": template},
                ).scalar_one_or_none()
                if ready is not True:
                    # An interrupted build is not marked ready and can be replaced.
                    if ready is not None:
                        connection.execute(
                            text(f'DROP DATABASE "{template}" WITH (FORCE)')
                        )
                    connection.execute(
                        text(f'CREATE DATABASE "{template}" TEMPLATE template0')
                    )
                    try:
                        _seed_database(admin_url.set(database=template))
                        connection.execute(
                            text(
                                f'ALTER DATABASE "{template}" WITH IS_TEMPLATE true ALLOW_CONNECTIONS false'
                            )
                        )
                    except BaseException:
                        connection.execute(
                            text(f'DROP DATABASE "{template}" WITH (FORCE)')
                        )
                        raise
                connection.execute(
                    text(f'CREATE DATABASE "{database}" TEMPLATE "{template}"')
                )
            finally:
                connection.execute(
                    text("SELECT pg_advisory_unlock(:key)"), {"key": _LOCK_ID}
                )
    finally:
        engine.dispose()
    return admin_url.set(database=database).render_as_string(hide_password=False)


def drop_world(url: str) -> None:
    """Remove only databases with the generated world-name format."""
    target = make_url(url)
    database = target.database
    if (
        target.get_backend_name() != "postgresql"
        or database is None
        or _WORLD_NAME.fullmatch(database) is None
    ):
        raise ValueError("Not a generated Chatter world URL")
    engine = create_engine(
        target.set(database=_admin_url().database),
        isolation_level="AUTOCOMMIT",
        poolclass=NullPool,
    )
    try:
        with engine.connect() as connection:
            connection.execute(
                text(f'DROP DATABASE IF EXISTS "{database}" WITH (FORCE)')
            )
    finally:
        engine.dispose()


if __name__ == "__main__":
    world_url = fresh_world()
    check_engine = create_engine(world_url, poolclass=NullPool)
    try:
        with check_engine.connect() as check:
            assert check.execute(
                text('SELECT count(*) FROM "user"')
            ).scalar_one() == len(seed.USERS)
            assert check.execute(
                text("SELECT count(*) FROM message")
            ).scalar_one() == len(seed.MESSAGES)
            assert check.execute(
                text("SELECT value FROM world_meta WHERE key = 'clock_us'")
            ).scalar_one() == str(seed.CLOCK_US)
    finally:
        check_engine.dispose()
        drop_world(world_url)
