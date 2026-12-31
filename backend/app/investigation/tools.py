"""Only canonical task references obtained from scoped assertions may cross a hop."""

import re
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import RowMapping

from app.access.service import Workspace
from app.assistant.answer import KEY, Claim, quote, statement
from app.knowledge.reducer import reduce_history
from app.knowledge.service import facts, visible
from app.search.encoder import TOKEN


def route(question: str) -> str | None:
    keys = set(KEY.findall(question.upper()))
    if len(keys) != 1 or not re.search(
        r"\b(dependenc(?:y|ies)|prerequisite[s]?|depends? on)\b",
        question,
        re.IGNORECASE,
    ):
        return None
    if not re.search(
        r"\b(status|state|history|trace|chain|blocked|delay|resolved|closed|done|finished|complete|completed)\b",
        question,
        re.IGNORECASE,
    ):
        return None
    return str(next(iter(keys)))


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    tool: Literal["dependencies", "history"]
    entity: UUID


class Result(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    claims: tuple[Claim, ...]
    next_id: UUID | None = None
    terminal: bool = False


class Denied(Exception):
    """No authorized and unambiguous evidence for this hop."""


class ReadTools:
    def __init__(self, w: Workspace, at: datetime):
        self.actor = w.actor
        self.rows = visible(w, effective=at)
        self.allowed = {r.entity for r in self.rows if r.kind == "issue"}
        self.sources = {str(r.id): r for r in self.rows}

    def root(self, key: str) -> UUID:
        matches = {
            r.entity for r in self.rows if r.kind == "issue" and r.stable_key == key
        }
        if len(matches) != 1:
            raise Denied
        return UUID(str(next(iter(matches))))

    def invoke(self, request: Request) -> Result:
        if request.entity not in self.allowed or request.tool not in (
            "dependencies",
            "history",
        ):
            raise Denied
        rows = [r for r in self.rows if r.entity == request.entity]
        result = project(rows, request.tool)
        if result.next_id and result.next_id not in self.allowed:
            raise Denied
        return result


def project(rows: list[RowMapping], tool: str) -> Result:
    current = {v.field: v for v in reduce_history(facts(rows))[0] if v.stop is None}
    dependency = current.get("depends_on")
    key = rows[0].stable_key
    sources = {str(r.id): r for r in rows}
    claims = []
    target = None
    if tool == "history":
        status = current.get("status")
        if not status or len(status.basis) > 6:
            raise Denied
        claims.append(statement(key, status))
        if status.label == "conflicting":
            claims.extend(quote(sources[i]) for i in status.basis)
    if dependency:
        if dependency.label != "confirmed" or len(dependency.basis) != 1:
            raise Denied
        target = sources[dependency.basis[0]].target
        if not target:
            raise Denied
        claims.append(statement(key, dependency))
    if not claims or len(claims) > 8:
        raise Denied
    refs = {i for c in claims for i in c.citation_ids}
    if (
        sum(len(TOKEN.findall(sources[i].excerpt)) for i in refs)
        + sum(len(TOKEN.findall(c.text)) for c in claims)
        > 1100
    ):
        raise Denied
    return Result(claims=tuple(claims), next_id=target, terminal=target is None)
