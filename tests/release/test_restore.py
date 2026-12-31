from secrets import token_hex
from time import monotonic

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from cryptography.fernet import Fernet, InvalidToken
from psycopg.conninfo import conninfo_to_dict
from tests.assurance.test_drills import seed, workspace
from tests.conftest import disposable_cluster
from tests.conftest import seed as seed_users

from app.core.bootstrap import provision
from app.core.db import build_engine
from app.rehearsal import capture, restore


@pytest.fixture
def isolated_cluster(tmp_path_factory):
    yield from disposable_cluster(tmp_path_factory)


def test_recovery(databases, tmp_path, monkeypatch, isolated_cluster):
    with psycopg.connect(databases[0], autocommit=True) as admin:
        admin.execute("CREATE DATABASE expansion")
    urls = [url.rsplit("/", 1)[0] + "/expansion" for url in databases]
    with psycopg.connect(urls[0]) as admin:
        admin.execute("GRANT CREATE, USAGE ON SCHEMA public TO memora_owner")
    monkeypatch.setenv("MIGRATION_DATABASE_URL", urls[0])
    command.upgrade(Config("alembic.ini"), "0001")
    engine = build_engine(urls[0])
    with engine.begin() as conn:
        seed_users(conn)
    engine.dispose()
    command.upgrade(Config("alembic.ini"), "0013")
    for k, v in conninfo_to_dict(urls[0]).items():
        monkeypatch.setenv("PGDATABASE" if k == "dbname" else "PG" + k.upper(), v)
    engine = build_engine(urls[3])
    raw = tmp_path / "raw"
    with engine.begin() as db:
        _, _, source, _, digest = seed(workspace(db), raw)
    engine.dispose()
    folder = tmp_path / "archive"
    cipher = Fernet(Fernet.generate_key())
    capture(folder, raw, cipher)
    with pytest.raises(FileExistsError):
        capture(folder, raw, cipher)
    start_window = monotonic()
    for _ in range(2):
        command.upgrade(Config("alembic.ini"), "head")
    with psycopg.connect("") as db:
        assert db.execute("SELECT version_num FROM alembic_version").fetchone() == (
            "0014",
        )
        assert db.execute("SELECT digest FROM artifacts").fetchone() == (digest,)
        db.execute("CREATE TABLE after_backup (id int)")
    print("post-capture loss window seconds", round(monotonic() - start_window, 3))
    target = tmp_path / "copy"
    with pytest.raises(InvalidToken):
        restore(folder, target, Fernet(Fernet.generate_key()))
    with pytest.raises(ValueError, match="separate cluster"):
        restore(folder, target, cipher)
    assert not target.exists()
    _, port, password = isolated_cluster
    dest = f"postgresql://fixture:{password}@127.0.0.1:{port}/postgres"
    provision(dest, token_hex(20), token_hex(20), token_hex(20), token_hex(20))
    monkeypatch.setenv("PGPORT", str(port))
    monkeypatch.setenv("PGPASSWORD", password)
    monkeypatch.setenv("PGDATABASE", "postgres")
    start = monotonic()
    name = restore(folder, target, cipher)
    with psycopg.connect("", dbname=name) as db:
        assert db.execute("SELECT to_regclass('after_backup')").fetchone() == (None,)
        assert db.execute("SELECT version_num FROM alembic_version").fetchone() == (
            "0013",
        )
    assert (target / str(source) / digest).read_bytes() == (
        raw / str(source) / digest
    ).read_bytes()
    print("restore seconds", round(monotonic() - start, 3))
    (folder / "db-0").write_bytes(b"broken")
    with pytest.raises(InvalidToken):
        restore(folder, tmp_path / "invalid", cipher)
