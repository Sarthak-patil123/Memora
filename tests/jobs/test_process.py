"""Real Redis and Celery recovery drill. Never use the user's running broker."""

import os
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text

from app.access.service import Workspace
from app.core.db import build_engine
from app.jobs.service import submit
from app.workers.dispatch import deliver, dispatch
from app.workers.tasks import sweep


@pytest.mark.skipif(
    os.getenv("RUN_BROKER_TESTS") != "1", reason="requires disposable redis-server"
)
def test_broker_loss_and_worker_crash(databases, admin, tmp_path, broker_tools):
    broker, running_worker, wait_until = broker_tools
    worker = build_engine(databases[3])
    dispatcher = build_engine(databases[4])

    def enqueue():
        with worker.begin() as db:
            return submit(
                Workspace(db, UUID(int=21), str(uuid4())),
                UUID(int=1),
                UUID(int=11),
                uuid4(),
            )["id"]

    def state(jid):
        with admin.connect() as db:
            return db.scalar(text("SELECT state FROM jobs WHERE id=:id"), {"id": jid})

    try:
        with broker() as (url, producer):
            committed = enqueue()
            dispatch(dispatcher, lambda jid: deliver(producer, jid))
            with running_worker(url, databases[3], tmp_path, "after") as marker:
                wait_until(lambda: marker.exists() and marker.stat().st_size > 0)
                assert marker.read_text() == str(committed)
                assert state(committed) == "succeeded"
            interrupted = enqueue()
            dispatch(dispatcher, lambda jid: deliver(producer, jid))
            with running_worker(url, databases[3], tmp_path, "before") as marker:
                wait_until(lambda: marker.exists() and marker.stat().st_size > 0)
                assert marker.read_text() == str(interrupted)
                assert state(interrupted) == "running"
            lost = enqueue()
            dispatch(dispatcher, lambda jid: deliver(producer, jid))
        # Stop the private broker with no persistence. Advance only fixture deadlines.
        with admin.begin() as db:
            db.execute(
                text("UPDATE jobs SET lease=now()-interval '1 second' WHERE id=:id"),
                {"id": interrupted},
            )
            db.execute(
                text("UPDATE jobs SET next_at=now()-interval '1 second' WHERE id=:id"),
                {"id": lost},
            )
            db.execute(
                text("UPDATE outbox SET sent=now()-interval '2 minutes' WHERE job=:id"),
                {"id": lost},
            )
        assert sweep(worker) == 2
        with broker() as (url, producer):
            deliver(producer, committed)
            dispatch(dispatcher, lambda jid: deliver(producer, jid))
            with running_worker(url, databases[3], tmp_path, "normal"):
                wait_until(lambda: state(interrupted) == state(lost) == "succeeded")
        with admin.connect() as db:
            for jid in [interrupted, lost, committed]:
                spans = db.execute(
                    text("""SELECT j.trace,a.traceparent,o.traceparent FROM jobs j JOIN attempts a ON a.job=j.id
                 JOIN outbox o ON o.job=j.id WHERE j.id=:id"""),
                    {"id": jid},
                ).all()
                assert spans and all(
                    worker_span
                    and worker_span[3:35] == parent[3:35] == trace.hex
                    and worker_span != parent
                    for trace, worker_span, parent in spans
                )
                assert (
                    db.scalar(
                        text("SELECT count(*) FROM probe_effects WHERE job=:id"),
                        {"id": jid},
                    )
                    == 1
                )
            assert (
                db.scalar(
                    text("SELECT count(*) FROM attempts WHERE job=:id"),
                    {"id": committed},
                )
                == 1
            )
    finally:
        worker.dispose()
        dispatcher.dispose()
