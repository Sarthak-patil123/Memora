from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict

from app.access.routes import Access, Key, P
from app.core.idempotency import prior, receipt
from app.search.index import activate, active, build_shadow
from app.search.service import Query, fuse, rank, search

router = APIRouter(prefix="/api/v1/orgs" + P + "/search", tags=["search"])


@router.post("")
def lookup(w: Access, org: UUID, project: UUID, body: Query) -> dict[str, Any]:
    return search(w, org, project, body)


class Build(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Switch(Build):
    generation: UUID
    expected: UUID | None


@router.get("/generations")
def generations(w: Access, org: UUID, project: UUID) -> dict[str, Any]:
    w.authorize(org, project, "jobs.operate")
    return {
        "active": active(w),
        "items": [
            dict(r)
            for r in w.rows(
                "SELECT id,created_at,manifest FROM search_generations ORDER BY created_at DESC LIMIT 20"
            )
        ],
    }


@router.post("/build", status_code=201)
def build(
    w: Access, org: UUID, project: UUID, key: Key, body: Build
) -> dict[str, UUID]:
    w.authorize(org, project, "jobs.operate", lock=True)
    route = f"{org}/{project}/search/build"
    old = prior(w, route, key, body)
    if old:
        return {"id": old}
    return receipt(w, route, key, body, build_shadow(w))


@router.post("/compare/{generation}")
def compare(
    w: Access, org: UUID, project: UUID, generation: UUID, body: Query
) -> dict[str, Any]:
    w.authorize(org, project, "jobs.operate")
    current = active(w)
    if not current:
        raise HTTPException(503, "No active generation")
    w.audit("search.compare", generation)
    return {
        "active": fuse(rank(w, body, current), body.k),
        "shadow": fuse(rank(w, body, generation), body.k),
    }


@router.post("/activate")
def switch(
    w: Access, org: UUID, project: UUID, key: Key, body: Switch
) -> dict[str, UUID]:
    w.authorize(org, project, "jobs.operate", lock=True)
    route = f"{org}/{project}/search/activate"
    old = prior(w, route, key, body)
    if old:
        return {"id": old}
    activate(w, body.generation, body.expected)
    return receipt(w, route, key, body, body.generation)
