"""Short fenced job transactions. Jobs are authoritative even if Redis loses messages."""

import logging
from dataclasses import dataclass
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import Connection, Engine, RowMapping, text

from app.access.service import Workspace
from app.assistant.service import complete
from app.core.telemetry import current_parent
from app.extraction import service as extraction
from app.handover.service import compose
from app.ingestion.service import Plan, commit_page, plan, prepare
from app.investigation import graph
from app.jobs.service import publish_intent, stop
from app.knowledge.service import rebuild
from app.search.index import update_index

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Ticket:
    job: UUID
    fence: int
    sync: Plan | None = None
    extract: bool = False
    investigation: bool = False


def locate(db: Connection, jid: UUID) -> tuple[Workspace, RowMapping] | None:
    route = (
        db.execute(text("SELECT * FROM job_routes(:id)"), {"id": jid})
        .mappings()
        .one_or_none()
    )
    if route is None:
        return None
    w = Workspace(db, route.actor, str(route.trace))
    try:
        w.authorize(route.org, route.project, "jobs.submit", lock=True)
    except HTTPException as exc:
        if exc.status_code not in (403, 404):
            raise
        allowed = False
    else:
        allowed = bool(
            w.rows(
                """SELECT 1 FROM users u,orgs o,projects p,jobs j
            WHERE u.id=:actor AND u.active AND o.id=:org AND p.id=:project
              AND j.id=:id AND j.org_epoch=o.epoch AND j.project_epoch=p.epoch""",
                id=jid,
            )
        )
    row = w.required(
        """SELECT *,lease<=clock_timestamp() AS expired,
        next_at<=clock_timestamp() AS due FROM jobs WHERE id=:id FOR UPDATE""",
        id=jid,
    )
    if row.state in ("succeeded", "cancelled", "failed"):
        return None
    if not allowed:
        stop(w, jid, "policy_changed")
        return None
    return w, row


def claim(engine: Engine, jid: UUID) -> Ticket | None:
    with engine.begin() as db:
        found = locate(db, jid)
        if not found:
            return None
        w, row = found
        if row.state != "queued":
            return None
        if w.required("SELECT job_count(:org,'running') AS total").total >= 2:
            w.write(
                "UPDATE jobs SET state='retry_wait',next_at=now()+interval '2 seconds' WHERE id=:id",
                id=jid,
            )
            return None
        sync = plan(w, row) if row.source else None
        if row.source and not sync:
            stop(w, jid, "policy_changed")
            return None
        current = w.required(
            """UPDATE jobs SET state='running',lease=clock_timestamp()+interval '90 seconds',
            fence=fence+1,progress=greatest(progress,10),error=NULL WHERE id=:id RETURNING fence""",
            id=jid,
        )
        w.write(
            """INSERT INTO attempts(org,project,job,fence,traceparent)
               VALUES(:org,:project,:id,:fence,:parent)""",
            parent=current_parent(),
            id=jid,
            fence=current.fence,
        )
        return Ticket(
            jid,
            current.fence,
            sync,
            row.kind == "extract",
            row.kind == "ask" and graph.initialize(w, jid),
        )


def finish(engine: Engine, ticket: Ticket) -> bool:
    if ticket.investigation:
        return graph.run(engine, ticket.job, ticket.fence, locate)
    if ticket.extract:
        return finish_extraction(engine, ticket)
    batch = prepare(ticket.sync) if ticket.sync else None
    with engine.begin() as db:
        found = locate(db, ticket.job)
        if not found:
            return False
        w, row = found
        if row.state != "running" or row.fence != ticket.fence or row.expired:
            return False
        if row.kind == "extract":
            return False
        if row.source:
            if not ticket.sync or not batch:
                return False
            accepted = commit_page(w, row, ticket.sync, batch)
            if accepted:
                update_index(w)
                rebuild(
                    w,
                    complete=w.required(
                        "SELECT state FROM jobs WHERE id=:id", id=row.id
                    ).state
                    == "succeeded",
                )
            return accepted
        if row.kind == "ask":
            return complete(w, row)
        if row.kind == "draft" and not compose(w, row):
            stop(w, row.id, "policy_changed")
            return False
        # Commit the logical effect and completion receipt together.
        updated = w.rows(
            """UPDATE jobs SET state='succeeded',progress=100,lease=NULL
           WHERE id=:id AND fence=:fence AND lease>clock_timestamp() RETURNING id""",
            id=ticket.job,
            fence=ticket.fence,
        )
        if not updated:
            if row.kind == "draft":
                raise TimeoutError("Draft lease expired")
            return False
        if row.kind == "probe":
            w.write(
                """INSERT INTO probe_effects(org,project,job,effect_key)
            VALUES(:org,:project,:id,:effect) ON CONFLICT(effect_key) DO NOTHING""",
                id=row.id,
                effect=row.effect_key,
            )
        w.write(
            """UPDATE attempts SET finished=now(),code='succeeded'
               WHERE job=:id AND fence=:fence""",
            id=row.id,
            fence=row.fence,
        )
        w.audit("job.succeeded", row.id, fence=row.fence)
        log.info("probe complete trace=%s job=%s fence=%s", w.trace, row.id, row.fence)
        return True


def finish_extraction(engine: Engine, ticket: Ticket) -> bool:
    def checked(db: Connection) -> tuple[Workspace, RowMapping] | None:
        found = locate(db, ticket.job)
        if found:
            w, row = found
            if (
                row.kind == "extract"
                and row.state == "running"
                and row.fence == ticket.fence
                and not row.expired
            ):
                if not plan(w, row):
                    stop(w, row.id, "policy_changed")
                    return None
                return w, row
        return None

    with engine.begin() as db:
        context = checked(db)
        if not context:
            return False
        call = extraction.reserve(*context)
    if not call:
        return False
    result = extraction.infer(call)
    with engine.begin() as db:
        context = checked(db)
        if not context:
            return False
        accepted = extraction.settle(*context, call, result)
        if accepted:
            rebuild(context[0])
        return accepted


def sweep(engine: Engine) -> int:
    with engine.connect() as db:
        candidates = db.scalars(text("SELECT id FROM job_routes(NULL)")).all()
    repaired = 0
    for jid in candidates:
        with engine.begin() as db:
            found = locate(db, jid)
            if not found:
                continue
            w, row = found
            if row.state == "running":
                if not row.expired:
                    continue
                w.write(
                    """UPDATE attempts SET code='lease_expired',finished=now()
                     WHERE job=:id AND fence=:fence""",
                    id=jid,
                    fence=row.fence,
                )
                if (
                    w.required(
                        """SELECT count(*) AS failures FROM attempts WHERE job=:id
                    AND code='lease_expired' AND fence>coalesce((SELECT max(fence)
                    FROM attempts WHERE job=:id AND code='page'),0)""",
                        id=jid,
                    ).failures
                    >= 3
                ):
                    if row.kind == "sync":
                        w.write(
                            "UPDATE scopes SET error='lease_expired' WHERE id=:source",
                            source=row.source,
                        )
                    w.write(
                        """UPDATE jobs SET state='failed',lease=NULL,error='lease_expired'
                         WHERE id=:id""",
                        id=jid,
                    )
                    w.audit("job.failed", jid, reason="lease_expired")
                    continue
            elif not row.due:
                continue
            w.write(
                """UPDATE jobs SET state='queued',lease=NULL,progress=0,
                      generation=generation+1,next_at=now()+interval '90 seconds'
                      WHERE id=:id""",
                id=jid,
            )
            publish_intent(w, jid, row.generation + 1)
            repaired += 1
    return repaired
