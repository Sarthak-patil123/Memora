"""Never use an existing database. Spin up a private PostgreSQL instance."""

import os
import secrets
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import UUID

import pytest
import redis
from alembic import command
from alembic.config import Config
from celery import Celery
from sqlalchemy import text

from app.core.bootstrap import provision
from app.core.db import build_engine


def pg(name, *args, **kwargs):
    executable = Path(os.getenv("PG_BIN", "")) / name
    subprocess.run([str(executable), *args], check=True, **kwargs)


@pytest.fixture(scope="session")
def cluster(tmp_path_factory):
    yield from disposable_cluster(tmp_path_factory)


def disposable_cluster(tmp_path_factory):
    root = tmp_path_factory.mktemp("memora-pg")
    data = root / "data"
    password = secrets.token_hex(24)
    pwfile = root / "pw"
    pwfile.write_text(password, encoding="ascii")
    pg(
        "initdb",
        "-D",
        data,
        "-U",
        "fixture",
        "-A",
        "scram-sha-256",
        "--pwfile",
        pwfile,
        "--locale=C",
        "-E",
        "UTF8",
    )
    pwfile.unlink()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    pg(
        "pg_ctl",
        "-D",
        data,
        "-l",
        root / "server.log",
        "-o",
        f"-h 127.0.0.1 -p {port}",
        "-w",
        "start",
    )
    try:
        yield root, port, password
    finally:
        pg("pg_ctl", "-D", data, "-w", "stop")


def seed(connection):
    for n in (1, 2):
        keys = {k: UUID(int=n + i * 10) for i, k in enumerate(("o", "p", "u", "m"))}
        keys["email"] = f"person{n}@example.test"
        for stmt in (
            "INSERT INTO users(id,email_key,active) VALUES(:u,:email,true)",
            "INSERT INTO orgs(id,name) VALUES(:o,'Demo')",
            "INSERT INTO projects(org,id,name) VALUES(:o,:p,'PAY')",
            "INSERT INTO org_members(org,id,user_id,active) VALUES(:o,:m,:u,true)",
            """INSERT INTO project_members(org,project,member,active)
               VALUES(:o,:p,:m,true)""",
        ):
            connection.execute(text(stmt), keys)


@pytest.fixture(scope="session")
def databases(cluster):
    root, port, password = cluster
    host = f"127.0.0.1:{port}"
    url = f"postgresql://fixture:{password}@{host}/postgres"
    app_password = secrets.token_hex(24)
    auth_password = secrets.token_hex(24)
    access_password = secrets.token_hex(24)
    dispatch_password = secrets.token_hex(24)
    provision(url, app_password, auth_password, access_password, dispatch_password)
    provision(url, app_password, auth_password, access_password, dispatch_password)
    config = Config("alembic.ini")
    source = build_engine(url)
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("MIGRATION_DATABASE_URL", url)
        command.upgrade(config, "0001")
        with source.begin() as connection:
            seed(connection)
        command.upgrade(config, "head")
        command.upgrade(config, "head")
        command.downgrade(config, "0001")
        command.upgrade(config, "head")
    env = dict(
        os.environ,
        PGHOST="127.0.0.1",
        PGPORT=str(port),
        PGUSER="fixture",
        PGPASSWORD=password,
    )
    backup = root / "fixture.dump"
    pg("pg_dump", "-Fc", "-f", backup, "postgres", env=env)
    pg("createdb", "restored", env=env)
    pg("pg_restore", "--exit-on-error", "-d", "restored", backup, env=env)
    source.dispose()
    yield (
        url.replace("/postgres", "/restored"),
        f"postgresql://memora_app:{app_password}@{host}/restored",
        f"postgresql://memora_auth:{auth_password}@{host}/restored",
        f"postgresql://memora_access:{access_password}@{host}/restored",
        f"postgresql://memora_dispatch:{dispatch_password}@{host}/restored",
    )


@pytest.fixture(scope="session")
def admin(databases):
    db = build_engine(databases[0])
    yield db
    db.dispose()


@pytest.fixture(scope="session")
def engine(databases):
    db = build_engine(databases[1], pool_size=1)
    yield db
    db.dispose()


def wait_until(check, timeout=30):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if check():
            return
        time.sleep(0.15)
    raise AssertionError("Timed out waiting for process checkpoint")


@contextmanager
def broker():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    password = secrets.token_hex(20)
    cmd = ["redis-server", "-"]
    if sys.platform == "win32":
        cmd = [
            "wsl.exe",
            "-d",
            os.getenv("MEMORA_WSL_DISTRO", "Ubuntu-24.04"),
            "--",
            *cmd,
        ]
    config = (
        f'bind 127.0.0.1\nport {port}\nsave ""\nappendonly no\nrequirepass {password}\n'
    )
    process = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL)
    assert process.stdin
    process.stdin.write(config.encode())
    process.stdin.close()
    url = f"redis://:{password}@127.0.0.1:{port}/0"
    client = redis.Redis.from_url(url, socket_connect_timeout=1, socket_timeout=1)

    def ready():
        if process.poll() is not None:
            raise AssertionError("Disposable redis-server stopped during startup")
        try:
            return client.ping()
        except (redis.ConnectionError, redis.TimeoutError):
            return False

    try:
        wait_until(ready)
        with Celery("producer", broker=url) as producer:
            yield url, producer
    finally:
        try:
            if process.poll() is None:
                client.shutdown(nosave=True)
                process.wait(timeout=5)
        finally:
            client.close()
            if process.poll() is None:
                process.kill()
                process.wait()


# Test-only pause at a real transaction boundary inside the solo worker.
WORKER = """
import os,time
from pathlib import Path
from app.workers import celery_app
finish=celery_app.finish
def checkpoint(engine,ticket):
    phase=os.environ['CHECKPOINT']
    if phase=='drain':
        marker=Path(os.environ['MARKER'])
        if marker.with_suffix('.arm').exists():
            marker.touch()
            for _ in range(300):
                if marker.with_suffix('.finish').exists():
                    break
                time.sleep(0.1)
            else:
                raise TimeoutError
        return finish(engine,ticket)
    if phase!='before':
        finish(engine,ticket)
    if phase!='normal':
        Path(os.environ['MARKER']).write_text(str(ticket.job))
        time.sleep(90)
celery_app.finish=checkpoint
celery_app.celery.worker_main(['worker','--pool=solo','--concurrency=1',
    '--without-gossip','--without-mingle','--without-heartbeat','--loglevel=WARNING'])
"""


@contextmanager
def running_worker(url, access_url, tmp_path, phase, *, observe_process=False):
    marker = tmp_path / phase
    env = {
        **os.environ,
        "BROKER_URL": url,
        "ARTIFACT_ROOT": str(tmp_path / "artifacts"),
        "ACCESS_DATABASE_URL": access_url,
        "CHECKPOINT": phase,
        "MARKER": str(marker),
    }
    process = subprocess.Popen(
        [sys.executable, "-c", WORKER], env=env, stdout=subprocess.DEVNULL
    )
    try:
        yield process if observe_process else marker
    finally:
        process.kill()
        process.wait(timeout=10)


@pytest.fixture
def broker_tools():
    return broker, running_worker, wait_until


@pytest.fixture
def release_db(cluster, databases):
    # Use the pristine migrated dump, never the application's configured database.
    root, port, password = cluster
    env = dict(
        os.environ,
        PGHOST="127.0.0.1",
        PGUSER="fixture",
        PGPORT=str(port),
        PGPASSWORD=password,
    )

    def restore(name, archive):
        pg("createdb", name, env=env)
        pg("pg_restore", "--exit-on-error", "-d", name, archive, env=env)

    copy = "assurance_" + secrets.token_hex(5)
    restore(copy, root / "fixture.dump")
    urls = [url.rsplit("/", 1)[0] + "/" + copy for url in databases]

    def recover():
        archive = root / "rehearsal.dump"
        pg("pg_dump", "-Fc", "-f", archive, copy, env=env)
        restore("rehearsal", archive)
        return urls[0].rsplit("/", 1)[0] + "/rehearsal"

    return urls, recover
