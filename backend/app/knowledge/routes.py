from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import RowMapping

from app.access.routes import Access, Key, P
from app.access.service import missing
from app.core.idempotency import prior, receipt
from app.knowledge.reducer import reduce_history
from app.knowledge.service import facts, queue, rebuild, reviewer, visible

router = APIRouter(prefix="/api/v1/orgs" + P, tags=["knowledge"])


def evidence(row: RowMapping) -> dict[str, Any]:
    return {
        k: row[k]
        for k in (
            "id",
            "entity",
            "field",
            "origin",
            "revision",
            "event_at",
            "excerpt",
            "start_pos",
            "stop_pos",
            "principal",
            "author",
            "reason",
            "target",
        )
    }


@router.get("/evidence/{id}")
def citation(w: Access, org: UUID, project: UUID, id: UUID) -> dict[str, Any]:
    w.authorize(org, project, "tasks.read")
    for r in visible(w):
        if r.evidence == id:
            w.audit("evidence.read", id)
            return evidence(r)
    raise missing()


@router.get("/knowledge")
@router.get("/timeline")
def timeline(
    w: Access,
    org: UUID,
    project: UUID,
    as_of: AwareDatetime | None = None,
    known_at: AwareDatetime | None = None,
    member: UUID | None = None,
) -> dict[str, Any]:
    w.authorize(org, project, "tasks.read")
    now = datetime.now(UTC)
    at = as_of or now
    generations = w.rows(
        """SELECT DISTINCT ON(entity) entity,id,seq,created_at FROM generations
    WHERE created_at<=:known ORDER BY entity,seq DESC""",
        known=known_at or now,
    )
    authorized = visible(w, known_at)
    items = []
    by_generation: dict[UUID, list[RowMapping]] = {}
    for row in w.rows(
        "SELECT * FROM versions WHERE generation=ANY(CAST(:ids AS uuid[])) ORDER BY field,valid_from",
        ids=[g.id for g in generations],
    ):
        by_generation.setdefault(row.generation, []).append(row)
    for g in generations:
        rows = [
            r
            for r in authorized
            if r.entity == g.entity and r.created_at <= g.created_at
        ]
        if not rows:
            continue
        versions = by_generation[g.id]
        history: list[dict[str, Any]]
        ids = {r.id for r in rows}
        # Recompute if consent or a verified attribution changed since this snapshot.
        if any(not set(v.basis) <= ids or v.field == "owner" for v in versions):
            intervals, _ = reduce_history(facts(rows))
            history = [
                {
                    "field": v.field,
                    "start": v.start,
                    "stop": v.stop,
                    "value": v.value,
                    "label": v.label,
                    "basis": v.basis,
                }
                for v in intervals
            ]
        else:
            history = [
                {
                    "field": v.field,
                    "start": v.valid_from,
                    "stop": v.valid_to,
                    "value": v.value,
                    "label": v.label,
                    "basis": v.basis,
                }
                for v in versions
            ]
        current = {
            v["field"]: v
            for v in history
            if v["start"] <= at and (v["stop"] is None or at < v["stop"])
        }
        if (
            not current
            or member
            and current.get("owner", {}).get("value") != str(member)
        ):
            continue
        items.append(
            {
                "id": g.entity,
                "key": rows[0].stable_key,
                "kind": rows[0].kind,
                "generation": g.seq,
                "recorded": g.created_at,
                "current": current,
                "history": history,
                "evidence": [
                    {
                        **evidence(r),
                        "evidence": r.evidence,
                        "value": r.value if r.field != "owner" else None,
                    }
                    for r in rows
                ],
            }
        )
    clocks = w.rows("""SELECT c.provider,s.last_ok,s.error FROM scopes s JOIN connections c ON c.id=s.connection
    WHERE c.active AND s.project=:project ORDER BY c.provider""")
    return {
        "items": items,
        "sources": [dict(c) for c in clocks],
        "refreshed": w.required(
            "SELECT refreshed FROM projects WHERE id=:project"
        ).refreshed,
    }


class Suggestion(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    reason: str = Field(min_length=1, max_length=250)
    assertion: UUID


class Resolution(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    version: int = Field(strict=True, ge=0)
    reason: str = Field(min_length=1, max_length=250)
    replacement: str = Field(min_length=1, max_length=512)


@router.get("/reviews")
def reviews(w: Access, org: UUID, project: UUID) -> dict[str, Any]:
    w.authorize(org, project, "jobs.operate")
    return {"items": [dict(r) for r in queue(w)]}


@router.post("/reviews", status_code=201)
def suggest(
    w: Access, org: UUID, project: UUID, key: Key, body: Suggestion
) -> dict[str, UUID]:
    w.authorize(org, project, "tasks.read", lock=True)
    if not any(r.id == body.assertion and r.field != "depends_on" for r in visible(w)):
        raise missing()
    route = f"{org}/{project}/reviews"
    old = prior(w, route, key, body)
    if old:
        return {"id": old}
    rows = w.rows(
        """INSERT INTO reviews(org,project,assertion,reviewer,reason)
    VALUES(:org,:project,:a,:reviewer,:reason) ON CONFLICT DO NOTHING RETURNING id""",
        a=body.assertion,
        reviewer=reviewer(w),
        reason=body.reason,
    )
    if not rows:
        raise HTTPException(409, "Review already open")
    w.audit("review.request", rows[0].id)
    return receipt(w, route, key, body, rows[0].id)


@router.post("/reviews/{id}/resolve")
def resolve(
    w: Access, org: UUID, project: UUID, id: UUID, key: Key, body: Resolution
) -> dict[str, UUID]:
    w.authorize(org, project, "jobs.operate", lock=True)
    review = next((r for r in queue(w) if r.id == id), None)
    if not review:
        raise missing()
    route = f"{org}/{project}/reviews/{id}/resolve"
    old = prior(w, route, key, body)
    if old:
        return {"id": old}
    if review.state != "open" or review.version != body.version:
        raise HTTPException(409, "Reload review")
    base = next(r for r in visible(w) if r.id == review.assertion)
    if base.field == "owner" and (
        not base.member or str(base.member) != body.replacement
    ):
        raise HTTPException(422, "Verified project mapping required")
    if base.field == "due":
        try:
            if date.fromisoformat(body.replacement).isoformat() != body.replacement:
                raise ValueError
        except ValueError as exc:
            raise HTTPException(422, "Use a calendar date") from exc
    if base.field == "depends_on":
        raise HTTPException(422, "A dependency requires a verified target")
    updated = w.required(
        """INSERT INTO assertions(org,project,entity,field,value,origin,event_at,evidence,author,verified)
    VALUES(:org,:project,:entity,:field,:value,'human',:at,:evidence,:actor,true) RETURNING id""",
        entity=base.entity,
        field=base.field,
        value=body.replacement,
        at=base.event_at,
        evidence=base.evidence,
    )
    w.write(
        """INSERT INTO corrections(org,project,review,replacement,author,reason)
    VALUES(:org,:project,:review,:replacement,:actor,:reason)""",
        review=id,
        replacement=updated.id,
        reason=body.reason,
    )
    w.write("UPDATE reviews SET state='resolved',version=version+1 WHERE id=:id", id=id)
    rebuild(w)
    w.audit("review.resolve", id, replacement=str(updated.id))
    return receipt(w, route, key, body, updated.id)
