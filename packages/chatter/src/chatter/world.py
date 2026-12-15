"""Seeded Postgres template creation and isolated database lifecycle."""

import hashlib
import json
import os
import re
from collections.abc import Sequence
from uuid import uuid4

from sqlalchemy import create_engine, create_mock_engine, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.engine.mock import MockConnection
from sqlalchemy.pool import NullPool
from sqlmodel import Session, SQLModel

from chatter import seed
from chatter.models import (
    Bot,
    Channel,
    Emoji,
    Member,
    Message,
    Reaction,
    Token,
    User,
    WorldMeta,
)
from chatter.wire import ts_key

__all__ = [
    "Channel",
    "Emoji",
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
_WORKSPACE_META = {
    "team_id": "T0000CHAT",
    "team": "Chatter",
    "url": "https://chatter.test/",
}


def _admin_url() -> URL:
    url = make_url(os.environ.get("CHATTER_ADMIN_URL", _ADMIN_DEFAULT))
    if url.get_backend_name() != "postgresql":
        raise ValueError("CHATTER_ADMIN_URL must use PostgreSQL")
    return url.set(drivername="postgresql+psycopg")


def _timestamp(value: str) -> int:
    seconds, micros = ts_key(value)
    return seconds * 1_000_000 + micros


MessageRow = tuple[str, str, str, str, str | None]  # as in seed.MESSAGES


def add_messages(session: Session, rows: Sequence[MessageRow]) -> None:
    """Insert messages the way the seed does; used for the seed and scenario setups."""
    # Flush parents before replies so the composite parent key is present.
    for replies in (False, True):
        for channel_id, ts, user_id, body, parent in rows:
            if (parent is not None) == replies:
                session.add(
                    Message(
                        channel_id=channel_id,
                        ts=_timestamp(ts),
                        user_id=user_id,
                        text=body,
                        thread_ts=None if parent is None else _timestamp(parent),
                    )
                )
        session.flush()


def add_world_messages(url: str, rows: Sequence[MessageRow]) -> None:
    """Commit extra messages into an existing world, through add_messages."""
    engine = create_engine(
        make_url(url).set(drivername="postgresql+psycopg"), poolclass=NullPool
    )
    try:
        with Session(engine) as session:
            add_messages(session, rows)
            session.commit()
    finally:
        engine.dispose()


def _seed_database(url: URL) -> None:
    engine = create_engine(url, poolclass=NullPool)
    try:
        SQLModel.metadata.create_all(engine)
        with Session(engine) as session:
            for name in seed.EMOJI:
                session.add(Emoji(name=name))
            for user_id, name, real_name, is_bot in seed.USERS:
                session.add(
                    User(
                        id=user_id,
                        name=name,
                        real_name=real_name,
                        display_name=name,
                        is_bot=is_bot,
                        email=seed.EMAILS.get(user_id, ""),
                    )
                )
            session.flush()
            for bot_id, app_id, bot_user, bot_name, updated in seed.BOTS:
                session.add(
                    Bot(
                        id=bot_id,
                        app_id=app_id,
                        user_id=bot_user,
                        name=bot_name,
                        updated=updated,
                    )
                )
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
            for channel_id, kind, created, creator in seed.DMS:
                session.add(
                    Channel(
                        id=channel_id,
                        name="",
                        is_private=True,
                        created=created,
                        creator=creator,
                        kind=kind,
                        dm_key=",".join(sorted(seed.MEMBERS[channel_id])),
                    )
                )
            for token, user_id in seed.TOKENS.items():
                scopes = seed.TOKEN_SCOPES.get(token)
                session.add(
                    Token(
                        token=token,
                        user_id=user_id,
                        scopes=None if scopes is None else ",".join(scopes),
                    )
                )
            session.flush()
            for channel_id, users in seed.MEMBERS.items():
                for user_id in users:
                    session.add(Member(channel_id=channel_id, user_id=user_id))
            add_messages(session, seed.MESSAGES)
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
            for key, value in _WORKSPACE_META.items():
                session.add(WorldMeta(key=key, value=value))
            session.commit()
    finally:
        engine.dispose()


def _template_fingerprint() -> str:
    ddl: list[str] = []
    engine: MockConnection = create_mock_engine(
        "postgresql+psycopg://",
        lambda statement, *args, **kwargs: ddl.append(
            str(statement.compile(dialect=engine.dialect))
        ),
    )
    SQLModel.metadata.create_all(engine)
    values = {
        name: getattr(seed, name)
        for name in (
            "USERS",
            "EMAILS",
            "BOTS",
            "TOKEN_SCOPES",
            "TOKENS",
            "CHANNELS",
            "DMS",
            "MEMBERS",
            "MESSAGES",
            "REACTIONS",
            "EMOJI",
            "CLOCK_US",
        )
    }
    payload = json.dumps(
        {"ddl": sorted(ddl), "seed": values, "workspace": _WORKSPACE_META},
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode()).hexdigest()[:32]


def fresh_world(*, database: str | None = None, prune_templates: bool = True) -> str:
    """Clone a seed template into a new database and return its psycopg URL.

    An explicit database must be a valid world name and must not already exist.
    Set prune_templates to False to preserve obsolete shared templates.
    """
    if database is not None and _WORLD_NAME.fullmatch(database) is None:
        raise ValueError("Not a valid Chatter world database name")
    if database is None:
        database = f"chatter_world_{uuid4().hex}"
    template = f"chatter_template_{_template_fingerprint()}"
    admin_url = _admin_url()
    engine = create_engine(admin_url, isolation_level="AUTOCOMMIT", poolclass=NullPool)
    try:
        with engine.connect() as connection:
            quote = connection.dialect.identifier_preparer.quote_identifier
            connection.execute(text("SELECT pg_advisory_lock(:key)"), {"key": _LOCK_ID})
            try:
                ready = connection.execute(
                    text("SELECT datistemplate FROM pg_database WHERE datname = :name"),
                    {"name": template},
                ).scalar_one_or_none()
                if ready is not True:
                    # An interrupted build is not marked ready and can be replaced.
                    if ready is not None:
                        connection.exec_driver_sql(
                            f"DROP DATABASE {quote(template)} WITH (FORCE)"
                        )
                    connection.exec_driver_sql(
                        f"CREATE DATABASE {quote(template)} TEMPLATE template0"
                    )
                    try:
                        _seed_database(admin_url.set(database=template))
                        connection.exec_driver_sql(
                            f"ALTER DATABASE {quote(template)} WITH IS_TEMPLATE true ALLOW_CONNECTIONS false"
                        )
                    except BaseException:
                        connection.exec_driver_sql(
                            f"DROP DATABASE {quote(template)} WITH (FORCE)"
                        )
                        raise
                if prune_templates:
                    obsolete = (
                        connection.execute(
                            text(
                                "SELECT datname FROM pg_database "
                                "WHERE starts_with(datname, 'chatter_template_') AND datname != :name"
                            ),
                            {"name": template},
                        )
                        .scalars()
                        .all()
                    )
                    for name in obsolete:
                        connection.exec_driver_sql(
                            f"ALTER DATABASE {quote(name)} IS_TEMPLATE false"
                        )
                        connection.exec_driver_sql(
                            f"DROP DATABASE {quote(name)} WITH (FORCE)"
                        )
            finally:
                connection.execute(
                    text("SELECT pg_advisory_unlock(:key)"), {"key": _LOCK_ID}
                )
            connection.exec_driver_sql(
                f"CREATE DATABASE {quote(database)} TEMPLATE {quote(template)}"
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
