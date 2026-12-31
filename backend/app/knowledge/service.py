"""Project-scoped temporal index for bounded fixture projects."""

import re
from datetime import datetime
from hashlib import sha256
from uuid import UUID, uuid5

from sqlalchemy import RowMapping

from app.access.service import Workspace
from app.knowledge.reducer import Fact, reduce_history

ACTIVE = """ FROM records d JOIN scopes s ON s.id=d.source JOIN connections c ON c.id=s.connection
WHERE d.org=:org AND d.project=:project AND c.active AND s.error IS DISTINCT FROM 'source_revoked'
AND NOT (SELECT deleted FROM revisions WHERE record=d.id ORDER BY event_at DESC,digest DESC LIMIT 1) """

VISIBLE = (
    """ FROM assertions a JOIN evidence e ON e.id=a.evidence JOIN revisions r ON r.id=e.revision
JOIN entities n ON n.id=a.entity LEFT JOIN identities i ON i.id=r.principal
LEFT JOIN mappings m ON m.identity=i.id AND m.valid_from<=now() AND m.valid_to IS NULL
LEFT JOIN project_members p ON p.id=m.member AND p.active
LEFT JOIN org_members u ON u.id=p.member AND u.active
WHERE a.org=:org AND a.project=:project AND r.record IN (SELECT d.id """
    + ACTIVE
    + """)
AND n.record IN (SELECT d.id """
    + ACTIVE
    + """)
AND (a.target IS NULL OR a.target IN (SELECT id FROM entities WHERE record IN (SELECT d.id """
    + ACTIVE
    + """)))
AND (a.origin='jira' OR r.id=(SELECT id FROM revisions WHERE record=r.record ORDER BY event_at DESC,digest DESC LIMIT 1)
OR n.record=r.record AND n.kind='issue') """
)


def visible(
    w: Workspace,
    known_at: datetime | None = None,
    *,
    entity_key: str | None = None,
    effective: datetime | None = None,
) -> list[RowMapping]:
    rows = w.rows(
        """SELECT a.*,e.revision,e.excerpt,e.start_pos,e.stop_pos,n.stable_key,n.kind,
    i.external AS principal,CASE WHEN u.active AND m.valid_from<=coalesce(CAST(:known AS timestamptz),now()) THEN p.id END AS member,r.source,r.record,
    (SELECT reason FROM corrections WHERE replacement=a.id) AS reason """
        + VISIBLE
        + " AND (CAST(:key AS text) IS NULL OR n.stable_key=:key) AND (CAST(:at AS timestamptz) IS NULL OR a.event_at<=:at) ORDER BY a.created_at,a.id",
        key=entity_key,
        at=effective,
        known=known_at,
    )

    # A resolution based on a dispute also depends on its other source.
    ids = {r.id for r in rows}
    hidden: set[UUID] = {
        r.replacement
        for r in w.rows("""SELECT x.replacement,c.left_id,c.right_id
        FROM corrections x JOIN reviews q ON q.id=x.review JOIN conflicts c ON c.id=q.conflict""")
        if not {r.left_id, r.right_id} <= ids
    }
    return [r for r in rows if r.id not in hidden]


def facts(rows: list[RowMapping]) -> list[Fact]:
    result = []
    for seq, r in enumerate(rows):
        value = r.value
        verified = r.verified
        if r.field == "owner":
            if r.origin == "jira":
                value = str(r.member) if r.member else None
                verified = bool(r.member)
            elif r.origin == "human":
                verified = bool(r.member and str(r.member) == value)
        result.append(
            Fact(
                str(r.id),
                r.field,
                value,
                r.event_at,
                r.origin,
                verified,
                seq if r.origin == "human" else 0,
            )
        )
    return result


def index(w: Workspace) -> None:
    rows = w.rows(
        """SELECT d.id AS record,d.kind,d.external,r.id AS revision,r.event_at,r.payload,r.source,
    o.data,i.external AS principal FROM records d JOIN revisions r ON r.record=d.id
    JOIN observations o ON o.revision=r.id AND o.parser=1 LEFT JOIN identities i ON i.id=r.principal
    WHERE d.kind IN ('issue','message','turn','comments') AND NOT r.deleted
    AND d.id IN (SELECT d.id """
        + ACTIVE
        + """) ORDER BY r.event_at,r.digest"""
    )
    keys: dict[str, UUID] = {}
    threads: dict[tuple[UUID, str], set[str]] = {}
    existing = {r.record for r in w.rows("SELECT record FROM entities")}
    for r in rows:
        key = r.data.get("key", r.external)
        if r.record not in existing:
            w.write(
                """INSERT INTO entities(org,project,id,record,kind,stable_key)
            VALUES(:org,:project,:id,:id,:kind,:key)""",
                id=r.record,
                key=key,
                kind=r.kind,
            )
            existing.add(r.record)
        if r.kind == "issue":
            keys[key] = r.record
        if r.kind == "message" and r.external == r.data["thread"]:
            threads[r.source, r.external] = set(
                re.findall(r"\bPAY-\d+\b", r.data["text"])
            )
    seen = {r.id for r in w.rows("SELECT id FROM assertions")}
    candidates = w.rows("""SELECT x.revision,c.execution,c.ordinal,c.body FROM candidates c
    JOIN executions x ON x.job=c.execution JOIN jobs j ON j.id=x.job WHERE j.state='succeeded'""")
    for r in rows:
        body = r.data.get("text", "")
        mentions = set(re.findall(r"\bPAY-\d+\b", body))
        if r.kind == "message" and not mentions:
            mentions = threads.get((r.source, r.data["thread"]), set())
        entity = (
            keys.get(next(iter(mentions)), r.record)
            if len(mentions) == 1 and r.kind != "issue"
            else r.record
        )

        def add(
            field: str,
            value: str | None,
            origin: str = "report",
            target: UUID | None = None,
            offset: int = 0,
            excerpt: str = "",
            tag: str = "",
            *,
            r: RowMapping = r,
            body: str = body,
            entity: UUID = entity,
        ) -> None:
            quote = excerpt or body
            if not quote:
                return
            aid = uuid5(r.revision, f"{entity}/{field}/{origin}/{target}/{tag}")
            if aid in seen:
                return
            w.write(
                """INSERT INTO evidence(org,project,id,revision,excerpt,start_pos,stop_pos,quote_hash)
            VALUES(:org,:project,:id,:rev,:quote,:start,:stop,:hash)""",
                id=aid,
                rev=r.revision,
                quote=quote,
                start=offset,
                stop=offset + len(quote),
                hash=sha256(quote.encode()).hexdigest(),
            )
            w.write(
                """INSERT INTO assertions(org,project,id,entity,field,value,origin,event_at,evidence,target)
            VALUES(:org,:project,:id,:entity,:field,:value,:origin,:at,:id,:target)""",
                id=aid,
                entity=entity,
                field=field,
                value=value,
                origin=origin,
                at=r.event_at,
                target=target,
            )
            seen.add(aid)

        if r.kind == "issue":
            for field in ("status", "title", "due", "owner"):
                value = r.principal if field == "owner" else r.data.get(field)
                add(field, value, "jira", excerpt=value or r.data["key"])
            for link in r.payload["fields"].get("issuelinks", []):
                other = link.get("inwardIssue", {}).get("key")
                if other in keys and link["type"]["name"] == "Blocks":
                    add("depends_on", other, "jira", keys[other], excerpt=other)
        else:
            add("discussion", body)
            lower = body.lower()
            if "looks fixed" in lower:
                add("status", "Done")
            if "waiting" in lower or "still pending" in lower:
                add("blocker", body)
            if "might own" in lower:
                add("owner", None)
            if "old deadline" in lower:
                add("old_deadline", body)
        for candidate in candidates:
            if candidate.revision == r.revision:
                item = candidate.body
                span = next(s for s in item["evidence"] if s["quote"] == item["value"])
                add(
                    "proposal." + item["kind"],
                    item["value"],
                    "candidate",
                    offset=span["start"],
                    excerpt=span["quote"],
                    tag=f"{candidate.execution}/{candidate.ordinal}",
                )


def reviewer(w: Workspace) -> UUID:
    return UUID(
        str(
            w.required("""SELECT m.user_id FROM project_members p JOIN org_members m ON m.id=p.member
    JOIN users u ON u.id=m.user_id WHERE p.project=:project AND p.active AND m.active AND u.active AND p.role='owner'
    ORDER BY m.user_id LIMIT 1""").user_id
        )
    )


def rebuild(w: Workspace, *, complete: bool = True) -> None:
    index(w)
    rows = visible(w)
    for entity in sorted({r.entity for r in rows}):
        w.required("SELECT id FROM entities WHERE id=:id FOR UPDATE", id=entity)
        selected = [r for r in rows if r.entity == entity]
        events = facts(selected)
        fingerprint = sha256(
            repr(sorted(events, key=lambda f: f.id)).encode()
        ).hexdigest()
        previous = w.rows(
            "SELECT seq,digest FROM generations WHERE entity=:id ORDER BY seq DESC LIMIT 1",
            id=entity,
        )
        if previous and previous[0].digest == fingerprint:
            continue
        intervals, pairs = reduce_history(events)
        generation = w.required(
            """INSERT INTO generations(org,project,entity,seq,digest)
        VALUES(:org,:project,:id,:seq,:hash) RETURNING id""",
            id=entity,
            seq=previous[0].seq + 1 if previous else 1,
            hash=fingerprint,
        ).id
        for v in intervals:
            w.write(
                """INSERT INTO versions(org,project,entity,generation,field,valid_from,valid_to,value,label,basis)
            VALUES(:org,:project,:entity,:gen,:field,:start,:stop,:value,:label,:basis)""",
                entity=entity,
                gen=generation,
                field=v.field,
                start=v.start,
                stop=v.stop,
                value=v.value,
                label=v.label,
                basis=[UUID(x) for x in v.basis],
            )
        for left, right in pairs:
            conflict = w.rows(
                """INSERT INTO conflicts(org,project,entity,left_id,right_id)
            VALUES(:org,:project,:entity,:l,:r) ON CONFLICT DO NOTHING RETURNING id""",
                entity=entity,
                l=left,
                r=right,
            )
            if conflict:
                basis = max(
                    (r for r in selected if str(r.id) in (left, right)),
                    key=lambda r: (r.event_at, r.origin == "jira", r.id),
                )
                w.write(
                    """INSERT INTO reviews(org,project,assertion,conflict,reviewer,reason)
                VALUES(:org,:project,:aid,:cid,:user,'Conflicting evidence')""",
                    aid=basis.id,
                    cid=conflict[0].id,
                    user=reviewer(w),
                )
    if complete and rows:
        w.write("""UPDATE projects SET refreshed=clock_timestamp() WHERE id=:project
        AND NOT EXISTS(SELECT 1 FROM scopes s JOIN connections c ON c.id=s.connection
        WHERE c.active AND s.project=:project AND (s.error IS NOT NULL OR s.last_ok IS NULL))
        AND NOT EXISTS(SELECT 1 FROM jobs WHERE kind='sync' AND state IN ('queued','running','retry_wait'))""")


def queue(w: Workspace) -> list[RowMapping]:
    ids = {r.id for r in visible(w)}
    return [
        r
        for r in w.rows("""SELECT q.*,c.left_id,c.right_id,a.field,n.stable_key FROM reviews q JOIN assertions a ON a.id=q.assertion
    JOIN entities n ON n.id=a.entity LEFT JOIN conflicts c ON c.id=q.conflict
    WHERE q.reviewer=:actor ORDER BY q.created_at DESC""")
        if r.assertion in ids and (not r.conflict or {r.left_id, r.right_id} <= ids)
    ]
