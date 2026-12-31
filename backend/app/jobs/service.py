from typing import Any
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import RowMapping

from app.access.service import Workspace, missing
from app.core.telemetry import job_parent, stage


def publish_intent(w: Workspace, jid: UUID, generation: int) -> None:
    route = w.required(
        """SELECT j.trace,(SELECT traceparent FROM outbox o WHERE o.job=j.id ORDER BY generation LIMIT 1) AS parent
    FROM jobs j WHERE j.id=:id""",
        id=jid,
    )
    trace = route.trace
    with stage("outbox", route.parent or job_parent(trace)):
        w.write(
            """INSERT INTO outbox(org,project,job,generation,traceparent)
               VALUES(:org,:project,:id,:generation,:parent)""",
            id=jid,
            generation=generation,
            parent=job_parent(trace),
        )


def status(row: RowMapping) -> dict[str, Any]:
    return {
        key: row[key]
        for key in (
            "id",
            "kind",
            "state",
            "progress",
            "error",
            "created_at",
            "replay_of",
            "fence",
        )
    }


def visible(
    w: Workspace, org: UUID, project: UUID, jid: UUID, *, lock: bool = False
) -> RowMapping:
    member = w.authorize(org, project, "project.read", lock=lock)
    row = w.required(
        "SELECT * FROM jobs WHERE id=:id" + (" FOR UPDATE" if lock else ""), id=jid
    )
    if row.actor != w.actor and (member.role != "owner" or row.kind == "ask"):
        raise missing()
    return row


def submit(
    w: Workspace,
    org: UUID,
    project: UUID,
    key: UUID,
    replay: UUID | None = None,
    reason: str | None = None,
    source: UUID | None = None,
    extraction: bool = False,
    ask: bool = False,
    draft: bool = False,
) -> dict[str, Any]:
    w.authorize(org, project, "jobs.operate" if replay else "jobs.submit", lock=True)
    if replay:
        original = w.required("SELECT source,kind FROM jobs WHERE id=:id", id=replay)
        if original.kind == "draft":
            raise HTTPException(409, "Rebuild from the transition")
        if original.kind == "ask":
            raise HTTPException(409, "Submit a new turn from the conversation")
        if original.kind == "extract":
            raise HTTPException(409, "Use review for extraction jobs")
        source = original.source
    if source:
        w.authorize(org, project, "sources.select", lock=True)
        w.required(
            """SELECT s.id FROM scopes s JOIN connections c ON s.connection=c.id
        WHERE s.id=:source AND s.project=:project AND s.org=:org AND c.active""",
            source=source,
        )
    old = w.rows("SELECT * FROM jobs WHERE actor=:actor AND request_key=:key", key=key)
    if old:
        if (
            (old[0].kind == "draft") != draft
            or (old[0].kind == "ask") != ask
            or (old[0].kind == "extract") != extraction
            or old[0].source != source
            or old[0].replay_of != replay
            or old[0].replay_reason != reason
        ):
            raise HTTPException(409, "Request key already used")
        return status(old[0])
    effect = uuid4()
    if replay:
        parent = w.required("SELECT state,effect_key FROM jobs WHERE id=:id", id=replay)
        if parent.state not in ("failed", "cancelled"):
            raise HTTPException(409, "Only failed or cancelled jobs can be replayed")
        effect = parent.effect_key
    if w.required("SELECT job_count(:org,'queued') AS total").total >= 100:
        raise HTTPException(429, "Organization queue is full")
    row = w.required(
        """INSERT INTO jobs(org,project,actor,trace,request_key,replay_of,replay_reason,
                effect_key,org_epoch,project_epoch,kind,source)
            SELECT :org,:project,:actor,:trace,:key,:parent,:reason,:effect,o.epoch,p.epoch,:kind,:source
            FROM orgs o JOIN projects p ON p.org=o.id WHERE p.id=:project AND o.id=:org
            RETURNING *""",
        trace=w.trace,
        key=key,
        parent=replay,
        reason=reason,
        effect=effect,
        kind="draft"
        if draft
        else "ask"
        if ask
        else "extract"
        if extraction
        else "sync"
        if source
        else "probe",
        source=source,
    )
    publish_intent(w, row.id, 0)
    w.audit("job.replay" if replay else "job.submit", row.id)
    return status(row)


def stop(w: Workspace, jid: UUID, reason: str) -> None:
    w.write(
        """UPDATE jobs SET state='cancelled',lease=NULL,error=:reason WHERE id=:id""",
        id=jid,
        reason=reason,
    )
    w.write(
        """UPDATE attempts SET finished=now(),code=:reason
             WHERE job=:id AND finished IS NULL""",
        id=jid,
        reason=reason,
    )
    w.write("UPDATE outbox SET sent=now() WHERE job=:id AND sent IS NULL", id=jid)
    w.audit("job.cancel", jid, reason=reason)


def cancel(w: Workspace, org: UUID, project: UUID, jid: UUID) -> dict[str, Any]:
    row = visible(w, org, project, jid, lock=True)
    if row.state in ("queued", "running", "retry_wait", "paused"):
        stop(w, jid, "cancelled")
        row = w.required("SELECT * FROM jobs WHERE id=:id", id=jid)
    return status(row)
