from uuid import UUID, uuid4

import pytest
from sqlalchemy import text

from app.access.service import Workspace
from app.core.db import build_engine
from app.jobs.service import cancel, submit
from app.workers.dispatch import dispatch
from app.workers.tasks import claim, finish, sweep


@pytest.fixture
def engines(databases):
    worker = build_engine(databases[3])
    dispatcher = build_engine(databases[4])
    yield worker, dispatcher
    worker.dispose()
    dispatcher.dispose()


def start(engine):
    actor = UUID(int=21)
    with engine.begin() as db:
        w = Workspace(db, actor, str(uuid4()))
        return submit(w, UUID(int=1), UUID(int=11), uuid4())["id"]


def test_expired_lease(engines, admin):
    worker, dispatcher = engines
    jid = start(worker)
    sent = []
    dispatch(dispatcher, sent.append)
    assert jid in sent
    first = claim(worker, jid)
    assert first and not claim(worker, jid)
    with admin.begin() as db:
        db.execute(
            text("UPDATE jobs SET lease=now()-interval '1 second' WHERE id=:id"),
            {"id": jid},
        )
    assert not finish(worker, first)
    sweep(worker)
    dispatch(dispatcher, sent.append)
    second = claim(worker, jid)
    assert second and second.fence > first.fence
    assert not finish(worker, first)
    assert finish(worker, second)
    assert not claim(worker, jid)
    assert not finish(worker, second)
    with admin.connect() as db:
        assert (
            db.scalar(
                text("SELECT count(*) FROM probe_effects WHERE job=:id"), {"id": jid}
            )
            == 1
        )


def test_lost_receipt(engines, admin):
    worker, dispatcher = engines
    jid = start(worker)
    sent = []

    def uncertain(job):
        sent.append(job)
        raise TimeoutError

    dispatch(dispatcher, uncertain)
    with admin.begin() as db:
        db.execute(text("UPDATE outbox SET due=now() WHERE job=:id"), {"id": jid})
    dispatch(dispatcher, sent.append)
    assert sent.count(jid) == 2
    assert finish(worker, claim(worker, jid))
    assert claim(worker, jid) is None


def test_cancel_wins(engines):
    worker, _ = engines
    jid = start(worker)
    ticket = claim(worker, jid)
    assert ticket
    with worker.begin() as db:
        w = Workspace(db, UUID(int=21), str(uuid4()))
        cancel(w, UUID(int=1), UUID(int=11), jid)
    assert not finish(worker, ticket)
    assert not claim(worker, jid)
