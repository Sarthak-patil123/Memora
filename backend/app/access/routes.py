from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StrictBool

from app.access.overview import summary
from app.access.service import Workspace
from app.auth.service import Auth
from app.core.telemetry import stage

router = APIRouter(prefix="/api/v1/orgs", tags=["workspaces"])
O = "/{org}"
P = O + "/projects/{project}"


def workspace(request: Request) -> Iterator[Workspace]:
    auth: Auth = request.app.state.auth
    if request.method != "GET" and request.headers.get("origin") != auth.origin:
        raise HTTPException(403, "Origin required")
    with auth.engine.begin() as identity:
        actor, _ = auth.principal(identity, request)
        with stage("pool"):
            connection = request.app.state.access.connect()
        with connection as db, db.begin():
            yield Workspace(db, actor, request.state.trace)


Access = Annotated[Workspace, Depends(workspace, scope="function")]
Key = Annotated[UUID, Header(alias="Idempotency-Key")]
Version = Annotated[int, Header(alias="If-Match", ge=0)]


class Name(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=120)


class Project(Name):
    description: str | None = Field(default=None, max_length=2000)


class OrganizationMember(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["admin", "member"]
    active: StrictBool


class ProjectMember(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["owner", "member", "reviewer", "incoming"]
    active: StrictBool


class Delegation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expires: AwareDatetime | None


class Collection(BaseModel):
    items: list[dict[str, Any]]


class Organizations(Collection):
    actor: UUID


@router.get("", response_model=Organizations)
def organizations(w: Access) -> dict[str, Any]:
    return {
        "actor": w.actor,
        "items": w.rows("""SELECT o.id,o.name,o.epoch,m.role FROM orgs o
      JOIN org_members m ON m.org=o.id WHERE m.user_id=:actor AND m.active ORDER BY o.name,o.id"""),
    }


@router.post("", status_code=201)
def create_org(w: Access, key: Key, body: Name) -> dict[str, UUID]:
    return w.create(None, key, body.name, None)


@router.get(O + "/projects", response_model=Collection)
def projects(w: Access, org: UUID) -> dict[str, Any]:
    member = w.authorize(org)
    return {
        "items": w.rows(
            """SELECT p.id,p.name,p.epoch,p.refreshed,m.role FROM projects p
        JOIN project_members m ON m.org=p.org AND m.project=p.id
        WHERE p.org=:org AND m.member=:mid AND m.active ORDER BY p.name,p.id""",
            mid=member.id,
        )
    }


@router.post(O + "/projects", status_code=201)
def create_project(w: Access, org: UUID, key: Key, body: Project) -> dict[str, UUID]:
    return w.create(org, key, body.name, body.description)


@router.get(P + "/overview")
def overview(w: Access, org: UUID, project: UUID) -> dict[str, Any]:
    member = w.authorize(org, project, "project.read")
    row = w.required("""SELECT p.id,p.name,p.description,p.epoch,p.refreshed,o.epoch AS org_epoch
            FROM projects p JOIN orgs o ON o.id=p.org WHERE p.id=:project AND p.org=:org""")
    return {**row, "actor": w.actor, "role": member.role, **summary(w, member)}


@router.get(O + "/members", response_model=Collection)
@router.get(P + "/members", response_model=Collection)
def members(w: Access, org: UUID, project: UUID | None = None) -> dict[str, Any]:
    return {"items": w.members(org, project)}


@router.put(O + "/members/{user}")
def edit_org(
    w: Access, org: UUID, user: UUID, body: OrganizationMember, version: Version
) -> dict[str, int]:
    return w.edit(org, None, user, body.role, body.active, version)


@router.put(P + "/members/{user}")
def edit_project(
    w: Access,
    org: UUID,
    project: UUID,
    user: UUID,
    body: ProjectMember,
    version: Version,
) -> dict[str, int]:
    return w.edit(org, project, user, body.role, body.active, version)


@router.put(P + "/grants/{user}", status_code=204)
def delegate(
    w: Access, org: UUID, project: UUID, user: UUID, body: Delegation, version: Version
) -> None:
    if body.expires and body.expires <= datetime.now(UTC):
        raise HTTPException(422, "Choose a future expiry")
    w.delegate(org, project, user, body.expires, version)


@router.get(O + "/audit", response_model=Collection)
@router.get(P + "/audit", response_model=Collection)
def history(w: Access, org: UUID, project: UUID | None = None) -> dict[str, Any]:
    w.authorize(org, project, "audit.read")
    return {
        "items": w.rows("""SELECT actor,resource,action,details,created_at FROM audit
        WHERE org=:org AND project IS NOT DISTINCT FROM CAST(:project AS uuid)
        ORDER BY created_at DESC,id DESC LIMIT 100""")
    }
