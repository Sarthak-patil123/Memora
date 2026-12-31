import json
from dataclasses import dataclass
from hashlib import sha256
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import RowMapping

from app.access.service import Workspace, missing
from app.core.idempotency import prior, receipt
from app.handover.contracts import Approval, Edit, Publish, Version
from app.knowledge.service import visible

SECTIONS = (
    "Purpose",
    "Phase and systems",
    "Responsibilities",
    "Completed",
    "Active",
    "Pending",
    "Blocked",
    "Due dates",
    "Risks and impact",
    "Decisions and rationale",
    "Contacts",
    "Dependencies",
    "Technical links",
    "Operating notes",
    "Gaps",
    "Recommended first actions",
)
Document = dict[str, Any]


def require_audience(expected: UUID | None, actual: UUID) -> None:
    if not expected or expected != actual:
        raise HTTPException(409, "Rebuild for the intended recipient")


def roster(w: Workspace) -> list[RowMapping]:
    return w.rows("""SELECT p.id,m.user_id,p.role FROM project_members p JOIN org_members m ON m.id=p.member
    JOIN users u ON u.id=m.user_id WHERE p.project=:project AND p.active AND m.active AND u.active ORDER BY p.id""")


def participants(w: Workspace, outgoing: UUID, incoming: UUID | None) -> None:
    eligible = {r.id for r in roster(w) if r.role in ("owner", "member")}
    if outgoing not in eligible or incoming and incoming not in eligible:
        raise missing()


def transition(w: Workspace, tid: UUID) -> RowMapping:
    return w.required("SELECT * FROM transitions WHERE id=:id", id=tid)


def category(field: str, value: str | None) -> str:
    if field == "status":
        return {
            "Done": "Completed",
            "Resolved": "Completed",
            "Closed": "Completed",
            "Blocked": "Blocked",
            "In Progress": "Active",
            "Reopened": "Active",
        }.get(value or "", "Pending")
    return {
        "owner": "Responsibilities",
        "depends_on": "Dependencies",
        "due": "Due dates",
        "blocker": "Risks and impact",
        "decision": "Decisions and rationale",
        "link": "Technical links",
    }.get(field, "Operating notes")


@dataclass(frozen=True)
class Evidence:
    sources: dict[UUID, RowMapping]
    coverage: list[Document]
    epochs: RowMapping
    current: list[RowMapping]


def evidence(w: Workspace) -> Evidence:
    sources = {r.id: r for r in visible(w)}
    coverage = [
        dict(r)
        for r in w.rows("""SELECT c.provider,s.selector,s.last_ok,(c.active AND s.error IS NULL AND s.last_ok IS NOT NULL) AS available
    FROM scopes s JOIN connections c ON c.id=s.connection WHERE s.project=:project ORDER BY s.id""")
    ]
    epochs = w.required(
        "SELECT o.epoch AS organization,p.epoch AS project FROM projects p JOIN orgs o ON p.org=o.id WHERE p.id=:project"
    )
    versions = w.rows("""WITH latest AS (SELECT DISTINCT ON(entity) entity,id FROM generations ORDER BY entity,seq DESC)
    SELECT v.* FROM versions v JOIN latest g ON v.generation=g.id WHERE valid_to IS NULL ORDER BY v.entity,v.field""")
    current = [v for v in versions if set(v.basis) <= sources.keys()]
    return Evidence(sources, coverage, epochs, current)


def projection(w: Workspace, t: RowMapping, view: Evidence | None = None) -> Document:
    participants(w, t.outgoing, t.incoming)
    data = view or evidence(w)
    current, sources, epochs, coverage = (
        data.current,
        data.sources,
        data.epochs,
        data.coverage,
    )
    owned = {
        v.entity
        for v in current
        if v.field == "owner"
        and v.label == "confirmed"
        and v.value == str(t.outgoing)
        and any(sources[i].member == t.outgoing for i in v.basis)
    }
    related = {
        sources[i].target
        for v in current
        if v.entity in owned and v.field == "depends_on"
        for i in v.basis
    }
    sections: dict[str, list[Document]] = {s: [] for s in SECTIONS}

    def note(section: str, message: str, label: str = "context") -> None:
        sections[section].append(
            {"text": message, "label": label, "citations": [], "version_ids": []}
        )

    note(
        "Purpose",
        f"{t.kind.title()} transfer from {t.outgoing}, {t.starts} to {t.ends or 'open ended'}",
    )
    if t.incoming:
        note("Contacts", f"Recipient {t.incoming}")
    if not owned:
        note(
            "Gaps",
            "No verified responsibilities. Check identity mappings and source coverage.",
            "unknown",
        )
    for c in coverage:
        note(
            "Phase and systems",
            f"{c['provider']} / {c['selector']} - last successful sync {c['last_ok'] or 'unknown'}",
        )
        if not c["available"]:
            note("Gaps", f"{c['provider']} unavailable or incomplete", "unknown")
    selected = owned | related
    for v in current:
        if v.entity not in selected:
            continue
        refs = [sources[i] for i in v.basis]
        section = category(v.field, v.value)
        if v.field == "owner" and v.entity not in owned:
            section = "Contacts"
        if v.label != "confirmed":
            note("Gaps", f"Verify {refs[0].stable_key} {v.field}", "unknown")
        sections[section].append(
            {
                "text": f"{refs[0].stable_key} / {v.field}: {v.value or 'unknown'}",
                "label": v.label,
                "version_ids": [str(v.id)],
                "updated_at": v.valid_from.isoformat(),
                "citations": [
                    {
                        "id": str(r.id),
                        "revision": str(r.revision),
                        "excerpt": r.excerpt,
                        "date": r.event_at.isoformat(),
                    }
                    for r in refs
                ],
            }
        )
    note(
        "Recommended first actions",
        "Confirm ownership, deadlines and unresolved dependencies with the outgoing member.",
        "recommendation",
    )
    for name, items in sections.items():
        if not items:
            note(name, "No evidence recorded.", "unknown")
    body = {
        "audience": t.incoming,
        "coverage": coverage,
        "epochs": dict(epochs),
        "sections": sections,
    }
    encoded = json.dumps(
        [body, [(str(r.id), str(r.member)) for r in sources.values()]],
        default=str,
        sort_keys=True,
    )
    return {**body, "digest": sha256(encoded.encode()).hexdigest()}


def latest(w: Workspace, tid: UUID) -> RowMapping | None:
    rows = w.rows(
        """SELECT s.*,d.cutoff,d.digest,(SELECT decision FROM approvals WHERE snapshot=s.id AND action='approve') AS disposition,coalesce((SELECT array_agg(action) FROM approvals WHERE snapshot=s.id),'{}') AS actions
    FROM snapshots s JOIN draft_requests d ON d.id=s.request WHERE s.transfer=:id ORDER BY seq DESC LIMIT 1""",
        id=tid,
    )
    return rows[0] if rows else None


def save(
    w: Workspace,
    tid: UUID,
    seq: int,
    request: UUID,
    body: Document,
    reason: str | None = None,
) -> UUID:
    if set(body["sections"]) != set(SECTIONS) or not all(body["sections"].values()):
        raise HTTPException(409, "Incomplete section manifest")
    row = w.required(
        """INSERT INTO snapshots(org,project,actor,transfer,seq,request,body,reason)
    VALUES(:org,:project,:actor,:id,:seq,:request,CAST(:body AS jsonb),:reason) RETURNING id""",
        id=tid,
        seq=seq,
        request=request,
        body=json.dumps(body, default=str),
        reason=reason,
    )
    ids = {
        UUID(ref)
        for items in body["sections"].values()
        for item in items
        for ref in item["version_ids"]
    }
    if ids:
        w.write(
            """INSERT INTO snapshot_refs(org,project,actor,snapshot,version)
        SELECT :org,:project,:actor,:id,unnest(CAST(:refs AS uuid[]))""",
            id=row.id,
            refs=list(ids),
        )
    w.audit("handover.version", tid, seq=seq)
    return UUID(str(row.id))


def compose(w: Workspace, job: RowMapping) -> bool:
    if w.authorize(job.org, job.project, lock=True).role != "owner":
        return False
    d = w.required("SELECT * FROM draft_requests WHERE job=:job", job=job.id)
    last = latest(w, d.transfer)
    if (last.seq if last else 0) != d.base:
        return False
    t = transition(w, d.transfer)
    body = projection(w, t)
    if body["digest"] != d.digest:
        return False
    save(w, t.id, d.base + 1, d.id, body)
    return True


def state(s: RowMapping) -> str:
    for action, label in [
        ("ack", "acknowledged"),
        ("publish", "published"),
        ("approve", "approved"),
    ]:
        if action in s.actions:
            return label
    return "draft"


def read(w: Workspace, member: RowMapping, tid: UUID, seq: int) -> RowMapping:
    t = transition(w, tid)
    s = latest(w, tid)
    if (
        not s
        or member.role != "owner"
        and (t.incoming != member.id or "publish" not in s.actions)
    ):
        raise missing()
    if seq != s.seq or projection(w, t)["digest"] != s.digest:
        raise HTTPException(409, "Stale handover. Rebuild and review.")
    return s


def check_recipient(w: Workspace, t: RowMapping, digest: str) -> None:
    person = next((p for p in roster(w) if p.id == t.incoming), None)
    if not person:
        raise missing()
    try:
        recipient = Workspace(w.db, person.user_id, w.trace)
        recipient.authorize(t.org, t.project, "tasks.read")
        if projection(recipient, t)["digest"] != digest:
            raise HTTPException(
                409, "Recipient evidence differs. Rebuild the transfer."
            )
    finally:
        w.bind(t.org, t.project)


def apply(
    w: Workspace,
    org: UUID,
    project: UUID,
    tid: UUID,
    key: UUID,
    body: Version,
    action: str,
) -> dict[str, UUID]:
    m = w.authorize(org, project, "tasks.read", lock=True)
    t = transition(w, tid)
    if action == "ack":
        if t.incoming != m.id:
            raise missing()
    elif m.role != "owner":
        raise missing()
    route = f"{project}/{tid}/{action}"
    old = prior(w, route, key, body)
    if old:
        participants(w, t.outgoing, t.incoming)
        return {"id": old}
    s = read(w, m, tid, body.seq)
    if isinstance(body, Edit):
        if body.section not in SECTIONS:
            raise HTTPException(422, "Unknown section")
        s.body["sections"][body.section].append(
            {
                "text": body.changes,
                "label": "flagged" if body.flag else "reviewer note",
                "author": str(w.actor),
                "reason": body.reason,
                "version_ids": [],
                "citations": [],
            }
        )
        result = save(w, tid, s.seq + 1, s.request, s.body, body.reason)
    else:
        decision = None
        if isinstance(body, Approval):
            decision = body.decision
            if decision == "confirmed" and any(
                item["label"]
                in {"conflicting", "flagged", "potentially unresolved", "unverified"}
                for items in s.body["sections"].values()
                for item in items
            ):
                raise HTTPException(
                    409, "Mark unresolved facts unknown before approval"
                )
        if isinstance(body, Publish):
            require_audience(t.incoming, body.recipient)
            check_recipient(w, t, s.digest)
            if "approve" not in s.actions:
                raise HTTPException(409, "Review this version first")
        if action == "ack" and "publish" not in s.actions:
            raise missing()
        if action in s.actions:
            raise HTTPException(409, "Already recorded")
        result = w.required(
            """INSERT INTO approvals(org,project,actor,snapshot,action,decision)
        VALUES(:org,:project,:actor,:snapshot,:action,:decision) RETURNING id""",
            snapshot=s.id,
            action=action,
            decision=decision,
        ).id
    w.audit("handover." + action, tid, seq=s.seq, audience=str(t.incoming))
    return receipt(w, route, key, body, result)
