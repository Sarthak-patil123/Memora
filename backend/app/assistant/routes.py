from typing import Any
from uuid import UUID

from fastapi import APIRouter
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from app.access.routes import Access, Key, P
from app.assistant.service import enqueue, history, thread_access
from app.core.idempotency import prior, receipt

router = APIRouter(prefix="/api/v1/orgs" + P + "/conversations", tags=["assistant"])


class NewThread(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=120)


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    question: str = Field(min_length=1, max_length=512)
    as_of: AwareDatetime | None = None


@router.post("", status_code=201)
def create(
    w: Access, org: UUID, project: UUID, key: Key, body: NewThread
) -> dict[str, UUID]:
    w.authorize(org, project, "tasks.read", lock=True)
    route = f"{org}/{project}/conversations"
    old = prior(w, route, key, body)
    if old:
        thread_access(w, org, project, old)
        return {"id": old}
    thread = w.required(
        """INSERT INTO conversations(org,project,owner,title)
    VALUES(:org,:project,:actor,:title) RETURNING id""",
        title=body.title,
    )
    w.audit("assistant.create", thread.id)
    return receipt(w, route, key, body, thread.id)


@router.get("")
def threads(w: Access, org: UUID, project: UUID) -> dict[str, Any]:
    w.authorize(org, project, "tasks.read")
    return {
        "items": [
            dict(r)
            for r in w.rows(
                "SELECT id,title FROM conversations WHERE owner=:actor ORDER BY created_at DESC LIMIT 50"
            )
        ]
    }


@router.post("/{thread}/messages", status_code=202)
def ask(
    w: Access, org: UUID, project: UUID, thread: UUID, key: Key, body: Question
) -> dict[str, Any]:
    return enqueue(w, org, project, thread, key, body.model_dump_json())


@router.get("/{thread}/messages")
def messages(w: Access, org: UUID, project: UUID, thread: UUID) -> dict[str, Any]:
    thread_access(w, org, project, thread)
    w.audit("assistant.history", thread)
    return {"items": history(w, thread)}
