"""Seed fidelity, relational constraints and isolation of disposable worlds."""

import multiprocessing
from concurrent.futures import ProcessPoolExecutor
from unittest.mock import MagicMock

import pytest
from sqlalchemy import BigInteger, Index, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.pool import NullPool
from sqlmodel import Session, SQLModel, col, create_engine, select

from chatter import seed, world
from chatter.world import (
    Channel,
    Emoji,
    Member,
    Message,
    Reaction,
    Token,
    User,
    WorldMeta,
    drop_world,
    fresh_world,
)


def micros(ts: str) -> int:
    seconds, fraction = ts.split(".")
    return int(seconds) * 1_000_000 + int(fraction)


@pytest.mark.parametrize(
    "database",
    ["", "postgres", "chatter_world_" + "a" * 31, "chatter_world_" + "A" * 32],
)
def test_fresh_world_rejects_invalid_database_before_provisioning(
    database: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    provision = MagicMock()
    monkeypatch.setattr(world, "create_engine", provision)
    with pytest.raises(ValueError, match="world database name"):
        fresh_world(database=database)
    provision.assert_not_called()


def test_explicit_world_lifecycle_preserves_templates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = MagicMock()
    connection = engine.connect.return_value.__enter__.return_value
    connection.dialect.identifier_preparer.quote_identifier.side_effect = lambda name: (
        f'"{name}"'
    )
    connection.execute.return_value.scalar_one_or_none.return_value = True
    monkeypatch.setattr(world, "create_engine", lambda *args, **kwargs: engine)
    database = "chatter_world_" + "a" * 32
    template = f"chatter_template_{world._template_fingerprint()}"

    url = fresh_world(database=database, prune_templates=False)
    assert make_url(url).database == database
    connection.exec_driver_sql.assert_called_once_with(
        f'CREATE DATABASE "{database}" TEMPLATE "{template}"'
    )
    assert not any(
        "starts_with" in str(call.args[0]) for call in connection.execute.call_args_list
    )

    connection.exec_driver_sql.reset_mock()
    connection.exec_driver_sql.side_effect = RuntimeError("database already exists")
    with pytest.raises(RuntimeError, match="already exists"):
        fresh_world(database=database, prune_templates=False)
    connection.exec_driver_sql.assert_called_once_with(
        f'CREATE DATABASE "{database}" TEMPLATE "{template}"'
    )

    drop_world(url)
    assert str(connection.execute.call_args.args[0]) == (
        f'DROP DATABASE IF EXISTS "{database}" WITH (FORCE)'
    )


def test_seeded_rows_and_types(world_url: str) -> None:
    engine = create_engine(world_url)
    try:
        with Session(engine) as session:
            users = session.exec(select(User)).all()
            assert len(users) == 5
            assert {(u.id, u.name, u.real_name, u.is_bot) for u in users} == set(
                seed.USERS
            )
            assert all(u.deleted is False and type(u.is_bot) is bool for u in users)
            assert {
                t.token: t.user_id for t in session.exec(select(Token)).all()
            } == seed.TOKENS
            channels = session.exec(select(Channel)).all()
            assert len(channels) == len(seed.CHANNELS) + len(seed.DMS) == 11
            assert {
                (c.id, c.name, c.is_private, c.is_archived, c.created, c.creator)
                for c in channels
                if c.kind == "channel"
            } == set(seed.CHANNELS)
            assert {
                (c.id, c.kind, c.created, c.creator, c.dm_key)
                for c in channels
                if c.kind != "channel"
            } == {
                (dm_id, kind, created, creator, ",".join(sorted(seed.MEMBERS[dm_id])))
                for dm_id, kind, created, creator in seed.DMS
            }
            assert all(
                type(c.created) is int
                and type(c.is_private) is bool
                and type(c.is_archived) is bool
                for c in channels
            )
            members = session.exec(select(Member)).all()
            assert len(members) == 23
            assert {(m.channel_id, m.user_id) for m in members} == {
                (channel_id, user_id)
                for channel_id, user_ids in seed.MEMBERS.items()
                for user_id in user_ids
            }
            messages = session.exec(select(Message)).all()
            assert len(messages) == 17
            assert {
                (m.channel_id, m.ts, m.user_id, m.text, m.thread_ts) for m in messages
            } == {
                (
                    channel_id,
                    micros(ts),
                    user_id,
                    body,
                    None if parent is None else micros(parent),
                )
                for channel_id, ts, user_id, body, parent in seed.MESSAGES
            }
            assert all(
                type(m.ts) is int and (m.thread_ts is None or type(m.thread_ts) is int)
                for m in messages
            )
            reactions = session.exec(select(Reaction).order_by(col(Reaction.id))).all()
            assert len(reactions) == 5
            assert [
                (r.channel_id, r.message_ts, r.name, r.user_id) for r in reactions
            ] == [
                (channel_id, micros(ts), name, user_id)
                for channel_id, ts, name, user_id in seed.REACTIONS
            ]
            assert all(
                type(r.id) is int and type(r.message_ts) is int for r in reactions
            )
            assert {e.name for e in session.exec(select(Emoji)).all()} == set(
                seed.EMOJI
            )
            clock = session.get(WorldMeta, "clock_us")
            assert clock is not None and clock.value == str(seed.CLOCK_US)
        assert any(
            constraint["name"] == "reaction_message_name_user_key"
            for constraint in inspect(engine).get_unique_constraints("reaction")
        )
        columns = {
            column["name"]: column["type"]
            for column in inspect(engine).get_columns("message")
        }
        assert isinstance(columns["ts"], BigInteger)
        assert isinstance(columns["thread_ts"], BigInteger)
    finally:
        engine.dispose()


@pytest.mark.parametrize(
    "statement",
    [
        "INSERT INTO token (token, user_id) VALUES ('new-token', 'UABSENT')",
        "INSERT INTO member (channel_id, user_id) VALUES ('CABSENT', 'U0000ANA')",
        "INSERT INTO member (channel_id, user_id) VALUES ('C0000GEN', 'UABSENT')",
        "INSERT INTO member (channel_id, user_id) VALUES ('C0000GEN', 'U0000ANA')",
        "INSERT INTO message (channel_id, ts, user_id, text) VALUES ('CABSENT', 1, 'U0000ANA', 'text')",
        "INSERT INTO message (channel_id, ts, user_id, text) VALUES ('C0000GEN', 1, 'UABSENT', 'text')",
        "INSERT INTO message (channel_id, ts, user_id, text, thread_ts) VALUES ('C0000GEN', 1, 'U0000ANA', 'text', 1793445000000200)",
        "INSERT INTO message (channel_id, ts, user_id, text) VALUES ('C0000GEN', 1793440800000100, 'U0000ANA', 'duplicate')",
        "INSERT INTO reaction (channel_id, message_ts, name, user_id) VALUES ('C0000GEN', 1, 'wave', 'U0000ANA')",
        "INSERT INTO reaction (channel_id, message_ts, name, user_id) VALUES ('C0000GEN', 1793440800000100, 'wave', 'UABSENT')",
        "INSERT INTO reaction (channel_id, message_ts, name, user_id) VALUES ('C0000GEN', 1793440800000100, 'wave', 'U0000BEN')",
    ],
)
def test_database_constraints(world_url: str, statement: str) -> None:
    engine = create_engine(world_url)
    try:
        with engine.connect() as connection:
            with pytest.raises(IntegrityError):
                connection.execute(text(statement))
            connection.rollback()
    finally:
        engine.dispose()


def test_template_fingerprint_includes_models(world_url: str) -> None:
    fingerprint = world._template_fingerprint()
    engine = create_engine(world_url)
    try:
        with engine.connect() as connection:
            assert (
                connection.execute(
                    text(
                        "SELECT datistemplate AND NOT datallowconn FROM pg_database WHERE datname = :name"
                    ),
                    {"name": f"chatter_template_{fingerprint}"},
                ).scalar_one()
                is True
            )
    finally:
        engine.dispose()


def test_fingerprint_tracks_seed_and_schema(monkeypatch: pytest.MonkeyPatch) -> None:
    original = world._template_fingerprint()
    with monkeypatch.context() as patch:
        patch.setattr(seed, "CLOCK_US", seed.CLOCK_US + 1)
        assert world._template_fingerprint() != original
    with monkeypatch.context() as patch:
        patch.setitem(world._WORKSPACE_META, "team_id", "TCHANGED")
        assert world._template_fingerprint() != original
    with monkeypatch.context() as patch:
        patch.setattr(seed, "TOKENS", dict(reversed(list(seed.TOKENS.items()))))
        assert world._template_fingerprint() == original
    table = SQLModel.metadata.tables["emoji"]
    index = Index("emoji_name_probe", table.c.name)
    try:
        assert world._template_fingerprint() != original
    finally:
        table.indexes.remove(index)
    assert world._template_fingerprint() == original


def test_world_isolation_and_pristine_template(world_url: str) -> None:
    first_engine = create_engine(world_url)
    with first_engine.connect() as connection:
        templates = set(
            connection.execute(
                text(
                    "SELECT datname FROM pg_database WHERE datistemplate AND datname LIKE 'chatter_template_%'"
                )
            ).scalars()
        )
    assert templates
    other_url = fresh_world()
    other_engine = create_engine(other_url)
    try:
        assert make_url(world_url).database != make_url(other_url).database
        with other_engine.connect() as connection:
            assert (
                set(
                    connection.execute(
                        text(
                            "SELECT datname FROM pg_database WHERE datistemplate AND datname LIKE 'chatter_template_%'"
                        )
                    ).scalars()
                )
                == templates
            )
        with Session(first_engine) as session:
            user = session.get(User, "U0000ANA")
            assert user is not None
            user.name = "changed"
            session.add(user)
            session.add(
                Message(
                    channel_id="C0000GEN",
                    ts=seed.CLOCK_US + 1,
                    user_id=user.id,
                    text="Isolated",
                )
            )
            clock = session.get(WorldMeta, "clock_us")
            assert clock is not None
            clock.value = str(seed.CLOCK_US + 1)
            session.add(clock)
            session.commit()
        with Session(other_engine) as session:
            user = session.get(User, "U0000ANA")
            assert user is not None and user.name == "ana"
            assert len(session.exec(select(Message)).all()) == len(seed.MESSAGES)
            clock = session.get(WorldMeta, "clock_us")
            assert clock is not None and clock.value == str(seed.CLOCK_US)
        third_url = fresh_world()
        third_engine = create_engine(third_url)
        try:
            with Session(third_engine) as session:
                user = session.get(User, "U0000ANA")
                assert user is not None and user.name == "ana"
                assert len(session.exec(select(Message)).all()) == len(seed.MESSAGES)
        finally:
            third_engine.dispose()
            drop_world(third_url)
    finally:
        first_engine.dispose()
        other_engine.dispose()
        drop_world(other_url)


def test_failed_build_preserves_old_template_then_cleans_up(
    world_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine = create_engine(
        world._admin_url(), isolation_level="AUTOCOMMIT", poolclass=NullPool
    )
    stale = 'chatter_template_stale"quoted:name'
    current = f"chatter_template_{world._template_fingerprint()}"
    broken = ""
    try:
        with engine.connect() as connection:
            quote = connection.dialect.identifier_preparer.quote_identifier
            connection.exec_driver_sql(
                f"CREATE DATABASE {quote(stale)} TEMPLATE template0"
            )
            connection.exec_driver_sql(
                f"ALTER DATABASE {quote(stale)} IS_TEMPLATE true"
            )
            with monkeypatch.context() as patch:
                patch.setattr(seed, "CLOCK_US", seed.CLOCK_US + 1)
                broken = f"chatter_template_{world._template_fingerprint()}"

                def fail_build(url: object) -> None:
                    raise RuntimeError("seed build failed")

                patch.setattr(world, "_seed_database", fail_build)
                with pytest.raises(RuntimeError, match="seed build failed"):
                    fresh_world()
            names = set(
                connection.execute(text("SELECT datname FROM pg_database")).scalars()
            )
            assert {stale, current} <= names
            assert broken not in names
            # An unfinished database for the current fingerprint is rebuilt.
            connection.exec_driver_sql(
                f"ALTER DATABASE {quote(current)} IS_TEMPLATE false"
            )
        recovered = fresh_world()
        try:
            with engine.connect() as connection:
                names = set(
                    connection.execute(
                        text("SELECT datname FROM pg_database")
                    ).scalars()
                )
                assert stale not in names
                assert current in names
        finally:
            drop_world(recovered)
    finally:
        with engine.connect() as connection:
            quote = connection.dialect.identifier_preparer.quote_identifier
            if connection.execute(
                text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": stale}
            ).scalar_one_or_none():
                connection.exec_driver_sql(
                    f"ALTER DATABASE {quote(stale)} IS_TEMPLATE false"
                )
                connection.exec_driver_sql(f"DROP DATABASE {quote(stale)} WITH (FORCE)")
        engine.dispose()


def _clone_summary() -> tuple[str, int]:
    url = fresh_world()
    engine = create_engine(url)
    try:
        with Session(engine) as session:
            return url, len(session.exec(select(Message)).all())
    finally:
        engine.dispose()
        drop_world(url)


def test_fresh_world_in_separate_processes(world_url: str) -> None:
    with ProcessPoolExecutor(
        max_workers=2, mp_context=multiprocessing.get_context("spawn")
    ) as pool:
        futures = [pool.submit(_clone_summary) for _ in range(2)]
        summaries = [future.result(timeout=30) for future in futures]
    assert len({world_url, *(url for url, _ in summaries)}) == 3
    assert [count for _, count in summaries] == [len(seed.MESSAGES)] * 2


def test_drop_world_removes_database_with_live_connection(world_url: str) -> None:
    engine = create_engine(world_url, poolclass=NullPool)
    try:
        with engine.connect() as connection:
            assert connection.execute(text("SELECT 1")).scalar_one() == 1
            drop_world(world_url)
            with pytest.raises(OperationalError):
                connection.execute(text("SELECT 1"))
        with pytest.raises(OperationalError), engine.connect():
            pass
    finally:
        engine.dispose()


@pytest.mark.parametrize(
    "url",
    [
        "sqlite:///local.db",
        "postgresql://localhost/postgres",
        "postgresql://localhost/chatter_template_abc",
    ],
)
def test_drop_world_rejects_nonworld_urls(url: str) -> None:
    with pytest.raises(ValueError):
        drop_world(url)
