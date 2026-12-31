import os
import secrets
from time import monotonic
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from pwdlib import PasswordHash
from tests.assurance.test_archive import workspace
from tests.release.test_smoke import probe

from app.core.db import build_engine
from app.jobs.service import submit
from app.main import create_app
from app.workers.dispatch import deliver, dispatch


@pytest.mark.skipif(
    os.getenv("RUN_BROKER_TESTS") != "1", reason="requires isolated Redis"
)
def test_rollout(release_db, tmp_path, monkeypatch, broker_tools):
    urls, _ = release_db
    password = secrets.token_urlsafe(24)
    secret = tmp_path / "secret"
    secret.write_text(password)
    with psycopg.connect(urls[0]) as db:
        db.execute(
            "UPDATE users SET password_hash=%s,email_key='release@example.org' WHERE email_key='person1@example.test'",
            (PasswordHash.recommended().hash(password),),
        )
    engine = build_engine(urls[3])
    with engine.begin() as db:
        w = workspace(db)
        org = w.create(None, uuid4(), "Release", None)["id"]
        project = w.create(org, uuid4(), "Smoke", None)["id"]
        w.authorize(org, project, "sources.select")
        conn = w.required(
            "INSERT INTO connections(org,provider,scenario) VALUES(:org,'jira','S03') RETURNING id"
        ).id
        source = w.required(
            "INSERT INTO scopes(org,project,connection,selector) VALUES(:org,:project,:c,'PAY') RETURNING id",
            c=conn,
        ).id
    engine.dispose()
    broker, worker, wait_until = broker_tools
    marker = tmp_path / "admit"
    marker.touch()
    origin = "https://localhost:8443"
    dispatcher = build_engine(urls[4])
    with (
        broker() as (url, producer),
        worker(url, urls[3], tmp_path, "drain", observe_process=True) as process,
    ):
        for key, value in {
            "DATABASE_URL": urls[1],
            "AUTH_DATABASE_URL": urls[2],
            "ACCESS_DATABASE_URL": urls[3],
            "REDIS_URL": url,
            "BROWSER_ORIGIN": origin,
            "MEMORA_ADMISSION_FILE": marker,
            "SMOKE_EMAIL": "release@example.org",
            "SMOKE_PASSWORD_FILE": secret,
            "SMOKE_ORG": org,
            "SMOKE_PROJECT": project,
            "SMOKE_SOURCE": source,
            "SMOKE_KEY": uuid4(),
        }.items():
            monkeypatch.setenv(key, str(value))
        with TestClient(
            create_app(), base_url=origin, headers={"Origin": origin}
        ) as client:

            def publish(request):
                if "/jobs/" in request.url.path:
                    dispatch(dispatcher, lambda jid: deliver(producer, jid))

            client.event_hooks["request"].append(publish)
            probe(client)
            (tmp_path / "drain.arm").touch()
            engine = build_engine(urls[3])
            with engine.begin() as db:
                submit(workspace(db), org, project, uuid4())
            engine.dispose()
            assert dispatch(dispatcher, lambda jid: deliver(producer, jid)) == 1
            wait_until((tmp_path / "drain").exists)
            marker.unlink()
            assert client.post("/api/v1/auth/login").status_code == 503
            start = monotonic()
            producer.control.shutdown()
            (tmp_path / "drain.finish").touch()
            assert process.wait(timeout=75) == 0
            with psycopg.connect(urls[0]) as db:
                assert db.execute("SELECT state FROM jobs").fetchall() == [
                    ("succeeded",),
                    ("succeeded",),
                ]
            assert monotonic() - start < 75
            print("drain seconds", round(monotonic() - start, 3))
    dispatcher.dispose()
