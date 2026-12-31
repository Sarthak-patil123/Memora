import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError


def test_owner_forced(admin):
    with admin.begin() as conn:
        conn.execute(text("SET LOCAL ROLE memora_owner"))
        assert conn.scalar(text("SELECT count(*) FROM projects")) == 0


def test_application_read_only(engine):
    with pytest.raises(DBAPIError) as failure, engine.begin() as conn:
        conn.execute(text("DELETE FROM projects"))
    assert failure.value.orig.sqlstate == "42501"


def test_restored(admin):
    with admin.connect() as conn:
        assert conn.scalar(text("SELECT version_num FROM alembic_version")) == "0014"
        assert conn.scalar(text("SELECT count(*) FROM projects WHERE name='PAY'")) == 2
