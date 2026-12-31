import json
import os
from dataclasses import dataclass
from datetime import timedelta
from hashlib import sha256
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import RowMapping

from app.access.service import Workspace
from app.connectors.simulated import Invalid, Limited, Revoked, Unavailable
from app.ingestion.normalize import Observation, normalize
from app.ingestion.storage import Artifacts
from app.jobs.service import publish_intent, stop
from simulation.replay import MockConnector, load


@dataclass(frozen=True)
class Plan:
    source: UUID
    scenario: str
    provider: str
    selector: str
    position: int
    tokens: dict[str, str]
    failures: int


@dataclass(frozen=True)
class Batch:
    digest: str
    size: int
    items: list[tuple[Observation, dict[str, Any]]]
    tokens: dict[str, str]
    position: int
    total: int


@dataclass(frozen=True)
class Failure:
    code: str
    delay: int = 0


def plan(w: Workspace, row: RowMapping) -> Plan | None:
    selections = w.rows(
        """SELECT s.selector,c.scenario,c.provider FROM scopes s
        JOIN connections c ON c.id=s.connection JOIN project_members p ON p.project=s.project
        JOIN org_members m ON m.id=p.member
        WHERE s.id=:source AND c.active AND m.user_id=:actor AND m.active AND p.active AND p.role='owner'""",
        source=row.source,
    )
    if not selections:
        return None
    s = selections[0]
    return Plan(
        row.source,
        s.scenario,
        s.provider,
        s.selector,
        row.position,
        row.tokens,
        row.page_failures,
    )


def prepare(p: Plan) -> Batch | Failure:
    root = os.getenv("ARTIFACT_ROOT")
    if not root:
        return Failure("storage_unconfigured")
    try:
        scenario = load(p.scenario)
        steps = sorted(
            (s for s in scenario.steps if s.provider == p.provider), key=lambda s: s.at
        )
        index = p.position + p.failures
        step = steps[index]
        if step.cursor != p.tokens.get(step.stream) and (
            # A redelivery of the immediately preceding page may repeat its input token.
            not index
            or step.file != steps[index - 1].file
            or step.stream != steps[index - 1].stream
            or step.cursor != steps[index - 1].cursor
        ):
            raise Invalid
        connector = MockConnector(
            step, index, scenario.clock + timedelta(seconds=step.at), None
        )
        page = connector.page(p.selector, step.stream, step.cursor)
        tokens = p.tokens.copy()
        if page.next_cursor:
            tokens[step.stream] = page.next_cursor
        else:
            tokens.pop(step.stream, None)
        if index + 1 == len(steps) and tokens:
            raise Invalid
        if (
            step.stream == "transcripts"
            and index + 1 == len(steps)
            and any(item.get("state") != "FILE_GENERATED" for item in page.items)
        ):
            return Failure("transcript_pending")
        items = [
            (normalize(step.stream, key, item, page.observed_at, p.selector), item)
            for key, item in zip(page.ids, page.items, strict=True)
        ]
        digest = Artifacts(Path(root), p.source).put(page.raw)
        return Batch(digest, len(page.raw), items, tokens, index + 1, len(steps))
    except (Limited, Unavailable) as exc:
        retry = (
            p.failures < 3
            and index + 1 < len(steps)
            and steps[index + 1].stream == step.stream
            and steps[index + 1].cursor == step.cursor
        )
        delay = exc.retry_after if isinstance(exc, Limited) else 2**p.failures
        return Failure("source_unavailable", max(1, delay) if retry else 0)
    except Revoked:
        return Failure("source_revoked")
    except OSError:
        return Failure("storage_unavailable")
    except (
        Invalid,
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        OverflowError,
        AttributeError,
        RecursionError,
    ):
        return Failure("invalid_page")


def persist(
    w: Workspace,
    source: UUID,
    artifact: UUID,
    item: Observation,
    payload: dict[str, Any],
) -> None:
    keys = {"source": source, "kind": item.kind, "external": item.external}
    w.write(
        """INSERT INTO records(org,project,source,kind,external)
    VALUES(:org,:project,:source,:kind,:external) ON CONFLICT DO NOTHING""",
        **keys,
    )
    record = w.required(
        "SELECT id FROM records WHERE source=:source AND kind=:kind AND external=:external",
        **keys,
    ).id
    principal = None
    if item.principal:
        w.write(
            """INSERT INTO identities(org,project,source,external)
        VALUES(:org,:project,:source,:external) ON CONFLICT DO NOTHING""",
            source=source,
            external=item.principal,
        )
        principal = w.required(
            "SELECT id FROM identities WHERE source=:source AND external=:external",
            source=source,
            external=item.principal,
        ).id
    native = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    revisions = w.rows(
        """INSERT INTO revisions(org,project,source,record,artifact,principal,digest,event_at,payload,deleted)
    VALUES(:org,:project,:source,:record,:artifact,:principal,:digest,:event,CAST(:payload AS jsonb),:deleted)
    ON CONFLICT(record,digest) DO NOTHING RETURNING id""",
        source=source,
        record=record,
        artifact=artifact,
        principal=principal,
        digest=sha256(native.encode()).hexdigest(),
        event=item.event,
        payload=native,
        deleted=item.deleted,
    )
    if not revisions:
        return
    w.write(
        """INSERT INTO observations(org,project,source,revision,parser,data)
    VALUES(:org,:project,:source,:revision,1,CAST(:data AS jsonb))""",
        source=source,
        revision=revisions[0].id,
        data=json.dumps(item.data),
    )
    if item.kind == "issue":
        w.write(
            """INSERT INTO tasks(org,project,source,record,revision)
        SELECT :org,:project,:source,:record,id FROM revisions WHERE record=:record
        ORDER BY event_at DESC,digest DESC LIMIT 1
        ON CONFLICT(record) DO UPDATE SET revision=excluded.revision""",
            source=source,
            record=record,
        )


def commit_page(
    w: Workspace, row: RowMapping, p: Plan, result: Batch | Failure
) -> bool:
    if plan(w, row) != p:
        stop(w, row.id, "policy_changed")
        return False
    if isinstance(result, Failure):
        if result.code == "source_revoked":
            w.write(
                "UPDATE scopes SET error=:code WHERE id=:source",
                source=p.source,
                code=result.code,
            )
            stop(w, row.id, result.code)
            return False
        state = "retry_wait" if result.delay else "failed"
        w.write(
            """UPDATE jobs SET state=:state,lease=NULL,error=:code,page_failures=page_failures+1,
        next_at=now()+make_interval(secs=>:delay) WHERE id=:id""",
            state=state,
            code=result.code,
            delay=result.delay,
            id=row.id,
        )
        w.write(
            "UPDATE scopes SET error=:code WHERE id=:source",
            source=p.source,
            code=result.code,
        )
        code = result.code
    else:
        w.write(
            """INSERT INTO artifacts(org,project,source,digest,size)
        VALUES(:org,:project,:source,:digest,:size) ON CONFLICT DO NOTHING""",
            source=p.source,
            digest=result.digest,
            size=result.size,
        )
        artifact = w.required(
            "SELECT id FROM artifacts WHERE source=:source AND digest=:digest",
            source=p.source,
            digest=result.digest,
        ).id
        for item, payload in result.items:
            persist(w, p.source, artifact, item, payload)
        done = result.position == result.total
        state = "succeeded" if done else "queued"
        code = "succeeded" if done else "page"
        w.write(
            """UPDATE jobs SET state=:state,position=:position,tokens=CAST(:tokens AS jsonb),
        lease=NULL,progress=:progress,generation=generation+1,page_failures=0,
        next_at=now()+interval '90 seconds' WHERE id=:id""",
            state=state,
            position=result.position,
            tokens=json.dumps(result.tokens),
            progress=result.position * 100 // result.total,
            id=row.id,
        )
        if done:
            w.write(
                "UPDATE scopes SET last_ok=now(),error=NULL WHERE id=:source",
                source=p.source,
            )
        else:
            publish_intent(w, row.id, row.generation + 1)
    w.write(
        "UPDATE attempts SET finished=now(),code=:code WHERE job=:id AND fence=:fence",
        code=code,
        id=row.id,
        fence=row.fence,
    )
    w.audit("sync." + state, row.id, code=code)
    return state in ("queued", "succeeded")
