"""Shared idempotency helpers for write endpoints across feature modules."""

from collections.abc import Sequence
from hashlib import sha256
from typing import Any, Protocol
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel
from sqlalchemy import RowMapping


class IdempotentWorkspace(Protocol):
    """Minimal workspace interface required for request idempotency checks."""

    def rows(self, sql: str, **params: Any) -> Sequence[RowMapping]: ...

    def write(self, sql: str, **params: Any) -> None: ...


def prior(
    workspace: IdempotentWorkspace,
    route: str,
    key: UUID,
    body: BaseModel,
) -> UUID | None:
    """Return an existing resource ID for a replayed idempotent request.

    Raises HTTP 409 if the same idempotency key was used with a different payload.
    """
    existing = workspace.rows(
        """SELECT body_hash, result FROM workspace_requests
        WHERE actor = :actor AND route = :route AND key = :key""",
        route=route,
        key=key,
    )
    if not existing:
        return None
    digest = sha256(body.model_dump_json().encode()).digest()
    if existing[0].body_hash != digest:
        raise HTTPException(409, "Request key already used")
    return UUID(str(existing[0].result))


def receipt(
    workspace: IdempotentWorkspace,
    route: str,
    key: UUID,
    body: BaseModel,
    result: UUID,
) -> dict[str, UUID]:
    """Persist an idempotency receipt for a newly created resource."""
    workspace.write(
        """INSERT INTO workspace_requests(actor, route, key, body_hash, result)
        VALUES(:actor, :route, :key, :digest, :result)""",
        route=route,
        key=key,
        digest=sha256(body.model_dump_json().encode()).digest(),
        result=result,
    )
    return {"id": result}
