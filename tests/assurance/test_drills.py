"""Disposable archive only. Never connect to an application deployment."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Barrier
from time import perf_counter
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from app.assistant.answer import answer
from app.core.db import build_engine
from app.ingestion.normalize import Observation
from app.ingestion.service import persist
from app.ingestion.storage import Artifacts
from app.jobs.service import submit
from app.jobs.telemetry import snapshot
from app.knowledge.service import rebuild
from app.search.index import update_index
from app.search.service import Query, search
from app.workers.tasks import claim, finish

from .test_archive import workspace


def seed(w, root):
    org = w.create(None, uuid4(), "Rehearsal", None)["id"]
    pid = w.create(org, uuid4(), "Rehearsal", None)["id"]
    w.authorize(org, pid, "tasks.read")
    conn = w.required(
        "INSERT INTO connections(org,provider,scenario) VALUES(:org,'jira','S03') RETURNING id"
    ).id
    source = w.required(
        "INSERT INTO scopes(org,project,connection,selector) VALUES(:org,:project,:c,'OPS') RETURNING id",
        c=conn,
    ).id
    data = {
        "key": "OPS-1",
        "title": "Backup sample",
        "status": "Blocked",
        "fields": {},
        "text": "Pending",
    }
    raw = json.dumps(data).encode()
    digest = Artifacts(root, source).put(raw)
    aid = w.required(
        "INSERT INTO artifacts(org,project,source,digest,size) VALUES(:org,:project,:s,:d,:n) RETURNING id",
        s=source,
        d=digest,
        n=len(raw),
    ).id
    persist(
        w,
        source,
        aid,
        Observation("issue", "OPS-1", datetime(2025, 1, 1, tzinfo=UTC), None, data),
        data,
    )
    rebuild(w)
    return org, pid, source, aid, digest


def test_archive_restore(release_db, tmp_path):
    urls, recover = release_db
    engine = build_engine(urls[3])
    with engine.begin() as db:
        org, pid, source, _, digest = seed(workspace(db), tmp_path / "original")
    engine.dispose()
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({str(source): digest}))
    start = perf_counter()
    restored = recover()
    db = build_engine(restored)
    with db.begin() as conn:
        assert conn.scalar(text("SELECT version_num FROM alembic_version")) == "0014"
        assert not conn.scalar(
            text(
                "SELECT count(*) FROM pg_constraint WHERE contype='f' AND NOT convalidated"
            )
        )
        assert conn.scalar(text("SELECT count(*) FROM artifacts")) == 1
        stored = conn.scalar(
            text("SELECT digest FROM artifacts WHERE source=:s"), {"s": source}
        )
        assert json.loads(manifest.read_text()) == {str(source): stored}
        target = Artifacts(tmp_path / "restored", source)
        assert not target.verify(stored)
        assert (
            target.put(Artifacts(tmp_path / "original", source).get(stored)) == stored
        )
        assert target.verify(stored)
    # Only the restored disposable database is taken offline.
    db.dispose()
    access = build_engine(urls[3].rsplit("/", 1)[0] + "/rehearsal")
    with access.begin() as conn:
        job = submit(workspace(conn), org, pid, uuid4())["id"]
    ticket = claim(access, job)
    assert ticket
    access.dispose()
    control = build_engine(urls[0])
    with control.connect().execution_options(isolation_level="AUTOCOMMIT") as admin:
        admin.execute(text("ALTER DATABASE rehearsal ALLOW_CONNECTIONS false"))
        try:
            with pytest.raises(OperationalError):
                finish(access, ticket)
        finally:
            admin.execute(text("ALTER DATABASE rehearsal ALLOW_CONNECTIONS true"))
    control.dispose()
    with access.begin() as conn:
        w = workspace(conn)
        w.authorize(org, pid, "jobs.submit")
        assert (
            w.required("SELECT state FROM jobs WHERE id=:job", job=job).state
            == "running"
        )
        assert not w.rows("SELECT 1 FROM probe_effects WHERE job=:job", job=job)
    assert finish(access, ticket)
    assert not finish(access, ticket)
    with access.begin() as conn:
        w = workspace(conn)
        w.authorize(org, pid, "tasks.read")
        assert (
            w.required(
                "SELECT count(*) AS n FROM probe_effects WHERE job=:job", job=job
            ).n
            == 1
        )
        result = answer(w, "OPS-1 status", None, None)
        assert result.claims[0].text.endswith("Blocked")
        assert (
            w.required(
                """SELECT r.artifact,a.digest FROM assertions x JOIN evidence e ON e.id=x.evidence
        JOIN revisions r ON r.id=e.revision JOIN artifacts a ON a.id=r.artifact WHERE x.id=:id""",
                id=result.claims[0].citation_ids[0],
            ).digest
            == stored
        )
    access.dispose()
    print("restore seconds", round(perf_counter() - start, 3))


def test_ten_readers(release_db, tmp_path):
    urls, _ = release_db
    engine = build_engine(urls[3], pool_size=10)
    with engine.begin() as db:
        w = workspace(db)
        org, pid, source, aid, _ = seed(w, tmp_path)
        for i in range(100):
            key = f"OPS-{100 + i}"
            data = {
                "key": key,
                "title": f"group{i // 5}",
                "fields": {},
                "status": "Open",
                "text": "sample " * 25980,
            }
            persist(
                w,
                source,
                aid,
                Observation("issue", key, datetime(2025, 1, 1, tzinfo=UTC), None, data),
                data,
            )
        rebuild(w)
        update_index(w)
        assert w.required("SELECT count(*) AS n FROM chunks").n == 10001
        for _ in range(50):
            submit(w, org, pid, uuid4())
        for name, sql in [
            (
                "identifier",
                "SELECT id FROM chunks WHERE issue='OPS-100' AND org=:org AND project=:project LIMIT 5",
            ),
            (
                "jobs",
                "SELECT id FROM jobs WHERE org=:org AND project=:project ORDER BY created_at DESC LIMIT 50",
            ),
            (
                "outbox",
                "SELECT id FROM outbox WHERE sent IS NULL AND due<=now() ORDER BY due,id LIMIT 16",
            ),
        ]:
            plan = w.required("EXPLAIN (ANALYZE,BUFFERS,FORMAT JSON) " + sql)[
                "QUERY PLAN"
            ][0]
            nodes = [plan["Plan"]]
            for node in nodes:
                nodes.extend(node.get("Plans", []))
            print(
                "plan",
                name,
                [
                    (node["Node Type"], node.get("Index Name"), node["Actual Rows"])
                    for node in nodes
                ],
                plan["Execution Time"],
            )
    engine.dispose()
    barrier = Barrier(10, timeout=45)

    def query(i):
        with engine.begin() as db:
            w = workspace(db)
            barrier.wait()
            start = perf_counter()
            rows = search(w, org, pid, Query(query=f"group{i}"))["items"]
            mid = perf_counter()
            assert {r["issue"] for r in rows} == {
                f"OPS-{100 + i * 5 + n}" for n in range(5)
            }
            result = answer(w, "OPS-1 status", None, None)
            assert result.claims[0].text.endswith("Blocked")
            after = perf_counter()
            assert snapshot(w, org, pid)["metrics"]["queued"] == 50
            return mid - start, after - mid, perf_counter() - after

    with ThreadPoolExecutor(10) as pool:
        timings = list(pool.map(query, range(20)))
    engine.dispose()
    print(
        "p95 retrieval, fixed and operations seconds",
        *[round(sorted(values)[18], 4) for values in zip(*timings, strict=True)],
    )

    for name, wave in [("first", timings[:10]), ("warm", timings[10:])]:
        print(
            name,
            "p95 seconds",
            *[round(max(values), 4) for values in zip(*wave, strict=True)],
        )
