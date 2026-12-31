from html import escape
from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Response

from app.access.routes import Access, Key, P
from app.access.service import missing
from app.core.idempotency import prior, receipt
from app.handover import service as svc
from app.handover.contracts import Approval, Draft, Edit, Publish, Transfer, Version
from app.jobs.service import status, submit

router = APIRouter(prefix="/api/v1/orgs" + P, tags=["handovers"])


def owner(w: Access, org: UUID, project: UUID) -> None:
    if w.authorize(org, project, "tasks.read", lock=True).role != "owner":
        raise HTTPException(403, "Owner required")


@router.post("/transitions", status_code=201)
def create(
    w: Access, org: UUID, project: UUID, body: Transfer, key: Key
) -> dict[str, UUID]:
    owner(w, org, project)
    svc.participants(w, body.outgoing, body.incoming)
    route = f"{org}/{project}/transitions"
    old = prior(w, route, key, body)
    if old:
        return {"id": old}
    row = w.required(
        """INSERT INTO transitions(org,project,actor,kind,outgoing,incoming,starts,ends)
    VALUES(:org,:project,:actor,:type,:outgoing,:incoming,:starts,:ends) RETURNING id""",
        **body.model_dump(),
    )
    w.write(
        "INSERT INTO handovers(org,project,actor,id,transition) VALUES(:org,:project,:actor,:id,:id)",
        id=row.id,
    )
    w.audit("transition.create", row.id)
    return receipt(w, route, key, body, row.id)


@router.get("/transitions/{tid}/preview")
def preview(w: Access, org: UUID, project: UUID, tid: UUID) -> dict[str, Any]:
    owner(w, org, project)
    w.audit("transition.preview", tid)
    return svc.projection(w, svc.transition(w, tid))


@router.post("/transitions/{tid}/draft", status_code=202)
def draft(
    w: Access, org: UUID, project: UUID, tid: UUID, key: Key, body: Draft
) -> dict[str, Any]:
    owner(w, org, project)
    t = svc.transition(w, tid)
    route = f"{project}/{tid}/draft"
    old = prior(w, route, key, body)
    if old:
        return status(w.required("SELECT * FROM jobs WHERE id=:id", id=old))
    if svc.projection(w, t)["digest"] != body.digest:
        raise HTTPException(409, "Refresh preview")
    if w.rows(
        """SELECT 1 FROM draft_requests d JOIN jobs j ON j.id=d.job
        WHERE d.transfer=:id AND j.state IN ('queued','running','retry_wait')""",
        id=tid,
    ):
        raise HTTPException(409, "Draft already queued")
    last = svc.latest(w, tid)
    if w.rows("SELECT 1 FROM jobs WHERE actor=:actor AND request_key=:key", key=key):
        raise HTTPException(409, "Request key already used")
    job = submit(w, org, project, key, draft=True)
    w.write(
        """INSERT INTO draft_requests(org,project,actor,transfer,job,cutoff,digest,base)
    VALUES(:org,:project,:actor,:tid,:job,clock_timestamp(),:digest,:base)""",
        tid=tid,
        job=job["id"],
        digest=body.digest,
        base=last.seq if last else 0,
    )
    receipt(w, route, key, body, job["id"])
    return job


@router.get("/handovers")
def listing(w: Access, org: UUID, project: UUID) -> dict[str, Any]:
    m = w.authorize(org, project, "tasks.read")
    items = []
    view = None
    for t in w.rows(
        "SELECT * FROM transitions WHERE :manager OR incoming=:mid ORDER BY created_at DESC LIMIT 50",
        manager=m.role == "owner",
        mid=m.id,
    ):
        s = svc.latest(w, t.id)
        if m.role != "owner" and (not s or "publish" not in s.actions):
            continue
        label = svc.state(s) if s else "preview"
        if s:
            try:
                view = view or svc.evidence(w)
                if svc.projection(w, t, view)["digest"] != s.digest:
                    label = "stale"
            except HTTPException:
                label = "stale"
        items.append(
            {
                "id": t.id,
                "type": t.kind,
                "starts": t.starts,
                "seq": s.seq if s else 0,
                "state": label,
                "incoming": t.incoming,
            }
        )
    return {
        "items": items,
        "member": m.id,
        "owner": m.role == "owner",
        "people": [dict(row) for row in svc.roster(w)] if m.role == "owner" else [],
    }


@router.get("/handovers/{tid}")
def detail(
    w: Access, org: UUID, project: UUID, tid: UUID, seq: int = Query(gt=0)
) -> dict[str, Any]:
    m = w.authorize(org, project, "tasks.read")
    s = svc.read(w, m, tid, seq)
    w.audit("handover.read", tid, seq=seq)
    return {
        **s.body,
        "seq": seq,
        "cutoff": s.cutoff,
        "state": svc.state(s),
        "disposition": s.disposition,
    }


@router.post("/handovers/{tid}/edits")
def edit(
    w: Access, org: UUID, project: UUID, tid: UUID, key: Key, body: Edit
) -> dict[str, UUID]:
    return svc.apply(w, org, project, tid, key, body, "edit")


@router.post("/handovers/{tid}/approve")
def approve(
    w: Access, org: UUID, project: UUID, tid: UUID, key: Key, body: Approval
) -> dict[str, UUID]:
    return svc.apply(w, org, project, tid, key, body, "approve")


@router.post("/handovers/{tid}/publish")
def publish(
    w: Access, org: UUID, project: UUID, tid: UUID, key: Key, body: Publish
) -> dict[str, UUID]:
    return svc.apply(w, org, project, tid, key, body, "publish")


@router.post("/handovers/{tid}/ack", status_code=204)
def ack(
    w: Access, org: UUID, project: UUID, tid: UUID, key: Key, body: Version
) -> Response:
    svc.apply(w, org, project, tid, key, body, "ack")
    return Response(status_code=204)


@router.get("/handovers/{tid}/export")
def export(
    w: Access, org: UUID, project: UUID, tid: UUID, seq: int = Query(gt=0)
) -> Response:
    try:
        m = w.authorize(org, project, "tasks.read")
        s = svc.read(w, m, tid, seq)
        if "publish" not in s.actions:
            raise missing()
    except HTTPException as exc:
        if exc.status_code not in (403, 404, 409):
            raise
        return Response(
            status_code=exc.status_code, headers={"Cache-Control": "no-store"}
        )
    w.audit("handover.export", tid, seq=seq, audience=s.body["audience"])
    html = [
        "<!doctype html><meta charset=utf-8><title>Memora handover</title>",
        f"<h1>Handover v{seq}</h1><p>{s.cutoff}</p>",
    ]
    if s.disposition == "mark_unknown":
        html.append("<p>Unresolved and flagged claims remain unknown.</p>")
    for name in svc.SECTIONS:
        html.append(f"<h2>{escape(name)}</h2>")
        for item in s.body["sections"][name]:
            html.append(
                f"<p>{escape(item['label'])} &mdash; {escape(item['text'])}</p>"
            )
            for ref in item["citations"]:
                html.append(
                    f"<blockquote>{escape(ref['excerpt'])} ({escape(ref['revision'])})</blockquote>"
                )
    return Response(
        "".join(html),
        media_type="text/html",
        headers={
            "Content-Disposition": f'attachment; filename="handover-v{seq}.html"',
            "Cache-Control": "no-store",
            "Content-Security-Policy": "default-src 'none'",
        },
    )
