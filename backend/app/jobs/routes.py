from typing import Any
from uuid import UUID

from fastapi import APIRouter, Response
from prometheus_client import CONTENT_TYPE_LATEST
from pydantic import BaseModel, ConfigDict, Field

from app.access.routes import Access, Key, P
from app.jobs.service import cancel, status, submit, visible
from app.jobs.telemetry import render, snapshot, trace

router = APIRouter(prefix="/api/v1/orgs" + P + "/jobs", tags=["jobs"])


class Probe(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Replay(Probe):
    reason: str = Field(min_length=1, max_length=250)


@router.post("/probe", status_code=202)
def enqueue(
    w: Access, org: UUID, project: UUID, key: Key, body: Probe
) -> dict[str, Any]:
    return submit(w, org, project, key)


@router.get("")
def jobs(w: Access, org: UUID, project: UUID) -> dict[str, Any]:
    actor = w.authorize(org, project, "project.read")
    rows = w.rows(
        """SELECT * FROM jobs WHERE actor=:actor OR (:operator AND kind<>'ask')
              ORDER BY created_at DESC,id DESC LIMIT 50""",
        operator=actor.role == "owner",
    )
    return {"items": [status(row) for row in rows]}


@router.get("/operations")
def dashboard(w: Access, org: UUID, project: UUID) -> dict[str, Any]:
    return snapshot(w, org, project)


@router.get("/metrics")
def metrics(w: Access, org: UUID, project: UUID) -> Response:
    return Response(content=render(w, org, project), media_type=CONTENT_TYPE_LATEST)


@router.get("/{job}/trace")
def job_trace(w: Access, org: UUID, project: UUID, job: UUID) -> dict[str, Any]:
    return trace(w, org, project, job)


@router.get("/{job}")
def detail(w: Access, org: UUID, project: UUID, job: UUID) -> dict[str, Any]:
    return status(visible(w, org, project, job))


@router.post("/{job}/cancel")
def cancel_job(w: Access, org: UUID, project: UUID, job: UUID) -> dict[str, Any]:
    return cancel(w, org, project, job)


@router.post("/{job}/replay", status_code=202)
def replay(
    w: Access, org: UUID, project: UUID, job: UUID, key: Key, body: Replay
) -> dict[str, Any]:
    return submit(w, org, project, key, job, body.reason)
