from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict

from app.access.routes import Access, Key, P
from app.jobs.service import submit

router = APIRouter(prefix="/api/v1/orgs" + P, tags=["imports"])


class Sync(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: UUID
    mode: Literal["full"]


@router.post("/syncs", status_code=202)
def sync(w: Access, org: UUID, project: UUID, key: Key, body: Sync) -> dict[str, Any]:
    return submit(w, org, project, key, source=body.source)


class TaskList(BaseModel):
    items: list[dict[str, Any]]
    next_cursor: None = None


@router.get("/tasks", response_model=TaskList)
def tasks(w: Access, org: UUID, project: UUID) -> dict[str, Any]:
    w.authorize(org, project, "tasks.read")
    return {
        "items": w.rows("""SELECT t.id,t.source,t.revision,r.event_at,o.data->>'key' AS key,
    o.data->>'title' AS title,CASE WHEN EXISTS(SELECT 1 FROM revisions v JOIN observations x ON x.revision=v.id
    WHERE v.record=t.record AND v.event_at=r.event_at AND x.parser=1
    AND x.data->>'status'<>o.data->>'status') THEN 'Disputed' ELSE o.data->>'status' END AS status,o.data->>'text' AS description,
    i.external AS assignee,CASE WHEN m.active THEN p.id END AS member,
    (SELECT count(*) FROM revisions v WHERE v.record=t.record) AS revisions
    FROM tasks t JOIN scopes s ON s.id=t.source JOIN connections c ON c.id=s.connection
    JOIN revisions r ON r.id=t.revision JOIN observations o ON o.revision=r.id AND o.parser=1
    LEFT JOIN identities i ON i.id=r.principal
    LEFT JOIN mappings a ON a.identity=i.id AND a.valid_from<=now() AND a.valid_to IS NULL
    LEFT JOIN project_members p ON p.id=a.member AND p.active
    LEFT JOIN org_members m ON m.id=p.member
    WHERE c.active AND s.error IS DISTINCT FROM 'source_revoked' AND NOT r.deleted AND t.org=:org AND t.project=:project
    ORDER BY r.event_at DESC,t.id DESC"""),
        "next_cursor": None,
    }
