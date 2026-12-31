"""Publish committed intents. Never hold a database lock during broker I/O."""

import logging
import os
import time
from collections.abc import Callable
from uuid import UUID, uuid4

from celery import Celery
from kombu.exceptions import OperationalError
from redis.exceptions import RedisError
from sqlalchemy import Engine, text
from sqlalchemy.exc import SQLAlchemyError

from app.core.db import build_engine
from app.core.telemetry import current_parent, stage

log = logging.getLogger(__name__)


def dispatch(engine: Engine, publish: Callable[[UUID], None], batch: int = 16) -> int:
    ticket = uuid4()
    with engine.begin() as db:
        rows = db.execute(
            text("""WITH candidates AS (
            SELECT id FROM outbox WHERE sent IS NULL AND due<=now()
            AND (lease IS NULL OR lease<=now())
            ORDER BY due,id LIMIT :batch FOR UPDATE SKIP LOCKED)
            UPDATE outbox o SET ticket=:ticket,lease=now()+interval '60 seconds'
            FROM candidates c WHERE o.id=c.id RETURNING o.id,o.job,o.traceparent"""),
            {"ticket": ticket, "batch": min(32, max(1, batch))},
        ).all()
    success = 0
    for event, jid, parent in rows:
        try:
            with stage("dispatch", parent):
                publish(jid)
        except (OperationalError, RedisError, OSError):
            log.warning("broker publish uncertain job=%s", jid)
            update = """failures=failures+1,lease=NULL,
                    due=now()+make_interval(secs=>least(60,power(2,least(6,failures+1)))+random())"""
        else:
            success += 1
            update = "sent=now(),lease=NULL"
        with engine.begin() as db:
            db.execute(
                text(
                    f"UPDATE outbox SET {update} WHERE id=:id AND ticket=:ticket AND sent IS NULL"
                ),
                {"id": event, "ticket": ticket},
            )
    return success


def deliver(producer: Celery, jid: UUID) -> None:
    producer.send_task(
        "memora.probe",
        kwargs={"job_id": str(jid)},
        queue="io",
        retry=False,
        headers={"traceparent": current_parent()},
    )


def main() -> None:
    from app.workers.celery_app import celery

    engine = build_engine(os.environ["DISPATCH_DATABASE_URL"], pool_size=1)

    def publish(jid: UUID) -> None:
        deliver(celery, jid)

    while True:
        try:
            if dispatch(engine, publish):
                continue
        except SQLAlchemyError:
            log.warning("dispatcher database unavailable")
        time.sleep(1)


if __name__ == "__main__":
    main()
