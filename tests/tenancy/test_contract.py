from uuid import UUID

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.core.db import Scope, transaction


def scope(n):
    return Scope(org=UUID(int=n), project=UUID(int=n + 10), actor=UUID(int=n + 20))


def test_scope_and_reuse(engine):
    with transaction(engine, scope(1)) as session:
        pid = session.scalar(text("SELECT pg_backend_pid()"))
        assert session.scalars(text("SELECT id FROM projects")).all() == [
            scope(1).project
        ]
        assert session.scalar(text("SELECT count(*) FROM project_members")) == 1
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT pg_backend_pid()")) == pid
        assert connection.scalar(text("SELECT count(*) FROM projects")) == 0
    with transaction(engine, scope(2)) as session:
        assert session.scalars(text("SELECT id FROM projects")).all() == [
            scope(2).project
        ]


def test_foreign_scope(engine):
    for bad in (
        Scope(scope(1).org, scope(2).project, scope(1).actor),
        Scope(scope(1).org, scope(1).project, scope(2).actor),
    ):
        with transaction(engine, bad) as session:
            assert session.scalar(text("SELECT count(*) FROM projects")) == 0


def test_rollback(engine):
    with pytest.raises(DBAPIError), transaction(engine, scope(1)) as session:
        pid = session.scalar(text("SELECT pg_backend_pid()"))
        session.execute(
            text("CREATE TEMP TABLE transient_state AS SELECT * FROM projects")
        )
        session.execute(text("SELECT 1/0"))
    with transaction(engine, scope(1)) as session:
        assert session.scalar(text("SELECT pg_backend_pid()")) == pid
        assert (
            session.scalar(text("SELECT to_regclass('pg_temp.transient_state')"))
            is None
        )
        assert session.scalar(text("SELECT name FROM projects")) == "PAY"


def test_foreign_project_fk(admin):
    with pytest.raises(IntegrityError) as error, admin.begin() as connection:
        connection.execute(
            text("UPDATE project_members SET project=:p WHERE org=:o"),
            {"p": scope(2).project, "o": scope(1).org},
        )
    assert error.value.orig.sqlstate == "23503"


def test_revocation_visible_on_next_transaction(admin, engine):
    with admin.begin() as conn:
        conn.execute(
            text("UPDATE project_members SET active=false WHERE org=:org"),
            {"org": scope(1).org},
        )
    try:
        with transaction(engine, scope(1)) as session:
            assert session.scalar(text("SELECT count(*) FROM projects")) == 0
    finally:
        with admin.begin() as conn:
            conn.execute(
                text("UPDATE project_members SET active=true WHERE org=:org"),
                {"org": scope(1).org},
            )


def test_concurrent_scopes(databases):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from app.core.db import build_engine

    pool = build_engine(databases[1], pool_size=2)
    barrier = Barrier(2)

    def read(n):
        with transaction(pool, scope(n)) as session:
            barrier.wait(timeout=5)
            return session.scalars(text("SELECT id FROM projects")).all()

    try:
        with ThreadPoolExecutor(max_workers=2) as workers:
            assert list(workers.map(read, (1, 2))) == [
                [scope(1).project],
                [scope(2).project],
            ]
    finally:
        pool.dispose()
