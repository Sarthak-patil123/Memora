from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import RowMapping

from app.access.service import Workspace
from app.assistant.answer import Answer, answer
from app.jobs.service import submit
from app.knowledge.service import visible
from app.search.encoder import TOKEN


def thread_access(
    w: Workspace, org: UUID, project: UUID, thread: UUID, *, lock: bool = False
) -> None:
    w.authorize(org, project, "tasks.read", lock=lock)
    w.required(
        "SELECT id FROM conversations WHERE owner=:actor AND id=:thread"
        + (" FOR UPDATE" if lock else ""),
        thread=thread,
    )


def enqueue(
    w: Workspace, org: UUID, project: UUID, thread: UUID, key: UUID, body: str
) -> dict[str, Any]:
    thread_access(w, org, project, thread, lock=True)
    job = submit(w, org, project, key, ask=True)
    existing = w.rows(
        "SELECT thread,body=CAST(:body AS jsonb) AS matches FROM messages WHERE job=:job AND role='question'",
        body=body,
        job=job["id"],
    )
    if existing:
        if existing[0].thread != thread or not existing[0].matches:
            raise HTTPException(409, "Request key already used")
        return job
    last = w.rows(
        """SELECT m.seq,j.state FROM messages m JOIN jobs j ON j.id=m.job
    WHERE m.thread=:thread ORDER BY seq DESC LIMIT 1""",
        thread=thread,
    )
    if last and last[0].state in ("queued", "running", "retry_wait"):
        raise HTTPException(409, "Wait for the previous answer")
    w.write(
        """INSERT INTO messages(org,project,owner,thread,seq,job,role,body)
    VALUES(:org,:project,:actor,:thread,:seq,:job,'question',CAST(:body AS jsonb))""",
        thread=thread,
        seq=last[0].seq + 1 if last else 1,
        job=job["id"],
        body=body,
    )
    return job


def citations(
    result: Answer, sources: dict[str, RowMapping]
) -> list[dict[str, Any]] | None:
    ids = sorted({v for claim in result.claims for v in claim.citation_ids})
    items = []
    for ref in ids:
        source = sources.get(ref)
        if not source:
            return None
        if (
            source.field == "owner"
            and any(
                ref in c.citation_ids and c.label == "confirmed" for c in result.claims
            )
            and (
                not source.member
                or not any(str(source.member) in c.text for c in result.claims)
            )
        ):
            return None
        items.append(
            {
                "id": ref,
                "revision": source.revision,
                "excerpt": source.excerpt,
                "date": source.event_at,
                "source": source.source,
                "field": source.field,
                "origin": source.origin,
                "evidence": source.evidence,
                "key": source.stable_key,
            }
        )
    return items


def history(w: Workspace, thread: UUID) -> list[dict[str, Any]]:
    rows = w.rows(
        """SELECT q.body,q.job,q.seq,j.state,a.body AS response,q.created_at,c.step,c.calls
    FROM messages q JOIN jobs j ON j.id=q.job LEFT JOIN messages a ON a.job=q.job AND a.role='answer'
    LEFT JOIN checkpoints c ON c.job=q.job WHERE q.thread=:thread AND q.role='question' ORDER BY q.seq DESC LIMIT 50""",
        thread=thread,
    )
    sources = {str(r.id): r for r in visible(w)}
    turns = []
    for row in reversed(rows):
        response = Answer.model_validate(row.response) if row.response else None
        refs = citations(response, sources) if response else []
        if refs is None:
            continue
        turns.append(
            {
                "job": row.job,
                "seq": row.seq,
                "investigation": {"steps": row.step, "calls": row.calls}
                if row.step is not None
                else None,
                "state": row.state,
                "created_at": row.created_at,
                **row.body,
                "answer": response,
                "citations": refs,
            }
        )
    return turns


def complete(
    w: Workspace, job: RowMapping, investigation: Answer | None = None
) -> bool:
    question = w.required(
        "SELECT * FROM messages WHERE job=:id AND role='question'", id=job.id
    )
    thread_access(w, job.org, job.project, question.thread, lock=True)
    prior = w.rows(
        "SELECT role,body FROM messages WHERE thread=:thread AND seq=:seq",
        thread=question.thread,
        seq=question.seq - 1,
    )
    sources = {str(r.id): r for r in visible(w)}
    previous = None
    if prior and prior[0].role == "answer":
        candidate = Answer.model_validate(prior[0].body)
        if (
            citations(candidate, sources) is not None
            and len(TOKEN.findall(candidate.model_dump_json())) <= 500
        ):
            previous = candidate
    date = question.body.get("as_of")
    result = (
        investigation
        if investigation is not None
        else answer(
            w,
            question.body["question"],
            previous,
            datetime.fromisoformat(date) if date else None,
        )
    )
    refs = citations(result, sources)
    if refs is None:
        result = Answer(gaps=["Evidence unavailable."])
        refs = []
    # The answer, its immutable source edges and the terminal job state commit together.
    if not w.rows(
        """UPDATE jobs SET state='succeeded',progress=100,lease=NULL
    WHERE id=:id AND fence=:fence AND lease>clock_timestamp() RETURNING id""",
        id=job.id,
        fence=job.fence,
    ):
        return False
    saved = w.required(
        """INSERT INTO messages(org,project,owner,thread,seq,job,role,body)
    VALUES(:org,:project,:actor,:thread,:seq,:job,'answer',CAST(:body AS jsonb)) RETURNING id""",
        thread=question.thread,
        seq=question.seq + 1,
        job=job.id,
        body=result.model_dump_json(),
    )
    for revision in {r["revision"] for r in refs}:
        w.write(
            """INSERT INTO message_refs(org,project,owner,message,revision)
        VALUES(:org,:project,:actor,:message,:revision)""",
            message=saved.id,
            revision=revision,
        )
    w.write(
        "UPDATE attempts SET finished=now(),code='succeeded' WHERE job=:id AND fence=:fence",
        id=job.id,
        fence=job.fence,
    )
    w.audit("assistant.answer", saved.id, citations=len(refs))
    return True
