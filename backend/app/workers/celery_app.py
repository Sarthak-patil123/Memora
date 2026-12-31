import os
from functools import lru_cache
from typing import Any
from uuid import UUID

from celery import Celery
from sqlalchemy import Engine

from app.core.db import build_engine
from app.core.telemetry import stage
from app.workers.tasks import claim, finish, sweep

celery = Celery("memora", broker=os.environ["BROKER_URL"])
celery.conf.update(
    task_default_queue="io",
    task_serializer="json",
    accept_content=["json"],
    task_ignore_result=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
    broker_transport_options={
        "visibility_timeout": 300,
        "socket_connect_timeout": 3,
        "socket_timeout": 5,
    },
    beat_schedule={"repair": {"task": "memora.repair", "schedule": 15.0}},
)


@lru_cache(maxsize=1)
def engine() -> Engine:
    return build_engine(os.environ["ACCESS_DATABASE_URL"], pool_size=1)


@celery.task(bind=True, name="memora.probe", time_limit=60, soft_time_limit=50)  # type: ignore[untyped-decorator]
def probe(self: Any, job_id: str) -> None:
    parent = (self.request.headers or {}).get("traceparent")
    with stage("worker", parent if isinstance(parent, str) else None):
        ticket = claim(engine(), UUID(job_id))
        if ticket:
            finish(engine(), ticket)


@celery.task(name="memora.repair", time_limit=60, soft_time_limit=50)  # type: ignore[untyped-decorator]
def repair() -> None:
    sweep(engine())
