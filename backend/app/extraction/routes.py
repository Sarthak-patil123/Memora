import json
import os
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.access.routes import Access, Key, P
from app.access.service import missing
from app.ai.providers import digest
from app.extraction.contracts import PROMPT_VERSION, SCHEMA_VERSION, segments
from app.extraction.service import CURRENT, ledger, read_input, resolve
from app.jobs.service import publish_intent, status, submit

router = APIRouter(prefix="/api/v1/orgs" + P, tags=["candidate review"])


def _default_lane() -> Literal["mock", "gpt"]:
    if (
        os.getenv("MODEL_PROVIDER", "mock").lower() in ("openai", "gemini")
        and os.getenv("EXTERNAL_AI_ENABLED", "false").lower() in ("true", "1", "yes")
        and os.getenv("ALLOW_PAID_EXTRACTION", "no").lower() in ("true", "1", "yes")
    ):
        return "gpt"
    return "mock"


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: UUID
    start: int = Field(default=0, ge=0, strict=True)
    lane: Literal["mock", "gpt"] | None = None


@router.post("/extractions", status_code=202)
def enqueue(
    w: Access, org: UUID, project: UUID, key: Key, body: Request
) -> dict[str, Any]:
    w.authorize(org, project, "jobs.operate", lock=True)
    segment = resolve(w, body.revision, body.start)
    if not segment:
        raise missing()
    scope = w.required(
        """SELECT t.source,p.epoch AS pe,o.epoch AS oe FROM revisions t JOIN projects p ON p.id=t.project
    JOIN orgs o ON o.id=t.org WHERE t.id=:rev""",
        rev=body.revision,
    )
    lane = body.lane or _default_lane()
    if lane == "mock":
        model = "recorded-v1"
    elif os.getenv("MODEL_PROVIDER", "mock").lower() == "gemini":
        model = os.getenv("GEMINI_CHAT_MODEL", "gemini-2.5-flash")
    else:
        model = os.getenv("OPENAI_CHAT_MODEL", "gpt-4.1-mini")
    config: dict[str, Any] = {
        "lane": lane,
        "model": model,
        "prompt": PROMPT_VERSION,
        "schema": SCHEMA_VERSION,
        "tools": [],
        "input": digest(segment.text),
        "subject": segment.subject,
        "max_output": 800,
        "parser": 1,
    }
    fingerprint = digest(
        json.dumps(
            [
                str(org),
                str(project),
                str(w.actor),
                scope.oe,
                scope.pe,
                body.model_dump(mode="json"),
                config,
            ],
            sort_keys=True,
        )
    )
    existing = w.rows(
        """SELECT j.*,e.key FROM jobs j LEFT JOIN executions e ON j.id=e.job
    WHERE (j.actor=:actor AND j.request_key=:key) OR e.key=:hash""",
        key=key,
        hash=fingerprint,
    )
    if existing:
        if any(r.key != fingerprint for r in existing):
            raise HTTPException(409, "Request key already used")
        return status(existing[0])
    job = submit(w, org, project, key, source=scope.source, extraction=True)
    w.write(
        """INSERT INTO executions(org,project,source,job,revision,offset_start,key,config)
        VALUES(:org,:project,:source,:job,:rev,:start,:hash,CAST(:config AS jsonb))""",
        source=scope.source,
        job=job["id"],
        rev=body.revision,
        start=body.start,
        hash=fingerprint,
        config=json.dumps(config),
    )
    return job


class Resume(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(min_length=1, max_length=250, pattern=r"\S")


@router.post("/jobs/{job}/resume", status_code=202)
def resume(
    w: Access, org: UUID, project: UUID, job: UUID, body: Resume
) -> dict[str, Any]:
    w.authorize(org, project, "jobs.operate", lock=True)
    row = w.required(
        """SELECT j.*,e.revision,e.offset_start,e.config,e.held FROM jobs j JOIN executions e ON e.job=j.id
    WHERE j.id=:id AND j.actor=:actor FOR UPDATE""",
        id=job,
    )
    if not read_input(w, row):
        raise missing()
    if row.state != "paused" or row.held:
        raise HTTPException(409, "Execution requires reconciliation or is not paused")
    updated = w.required(
        """UPDATE jobs SET state='queued',error=NULL,generation=generation+1,next_at=now()+interval '90 seconds'
    WHERE id=:id AND org_epoch=(SELECT epoch FROM orgs WHERE id=:org)
    AND project_epoch=(SELECT epoch FROM projects WHERE id=:project) RETURNING *""",
        id=job,
    )
    publish_intent(w, job, updated.generation)
    w.audit("extraction.resume", job, reason=body.reason)
    return status(updated)


class Reconcile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    actual_inputs: int = Field(default=0, ge=0, le=3000, strict=True)
    actual_outputs: int = Field(default=0, ge=0, le=800, strict=True)
    reason: str = Field(min_length=1, max_length=250, pattern=r"\S")


@router.post("/jobs/{job}/reconcile", status_code=200)
def reconcile(
    w: Access, org: UUID, project: UUID, job: UUID, body: Reconcile
) -> dict[str, Any]:
    """Release a held meter reservation on a paused extraction job after operator check."""
    w.authorize(org, project, "jobs.operate", lock=True)
    row = w.required(
        """SELECT j.*,e.config,e.held,e.period,e.usage FROM jobs j JOIN executions e ON e.job=j.id
    WHERE j.id=:id AND j.actor=:actor FOR UPDATE""",
        id=job,
    )
    if row.state != "paused" or not row.held:
        raise HTTPException(409, "No held reservation to reconcile")
    usage = dict(row.usage)
    actual = body.actual_inputs * int(usage.get("input_price", 0)) + (
        body.actual_outputs * int(usage.get("output_price", 0))
    )
    if not ledger(w, row.config["lane"], row.period, -int(row.held), actual):
        raise HTTPException(409, "Budget reconciliation failed")
    usage["reconciled_reason"] = body.reason
    w.write(
        "UPDATE executions SET held=0,usage=CAST(:usage AS jsonb) WHERE job=:id",
        id=job,
        usage=json.dumps(usage),
    )
    w.audit("extraction.reconcile", job, reason=body.reason, actual=actual)
    return {"id": job, "held": 0, "actual": actual}


@router.get("/review")
def review(w: Access, org: UUID, project: UUID) -> dict[str, Any]:
    w.authorize(org, project, "jobs.operate")
    rows = w.rows(
        """SELECT j.id,j.state,j.error,e.config->>'lane' AS lane,e.revision,e.offset_start,
    e.held>0 AS held,j.actor=:actor AS mine,
    (SELECT coalesce(jsonb_agg(body ORDER BY ordinal),'[]') FROM candidates WHERE execution=j.id) AS proposals
    FROM executions e JOIN jobs j ON j.id=e.job WHERE e.revision IN (SELECT r.id """
        + CURRENT
        + """)
    ORDER BY j.created_at DESC,j.id LIMIT 50"""
    )
    inputs = [
        {"revision": s.revision, "start": s.start, "excerpt": s.text, "key": s.subject}
        for r in w.rows(
            "SELECT r.id AS revision,o.data,t.external " + CURRENT + " ORDER BY t.id"
        )
        for s in segments(
            str(r.revision), r.data["text"], r.data.get("key", r.external)
        )
    ]
    return {"items": [dict(row) for row in rows], "inputs": inputs}
