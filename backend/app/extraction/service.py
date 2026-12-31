import json
import os
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import RowMapping

from app.access.service import Workspace
from app.ai.providers import GPT, Recorded, Result, digest
from app.core.telemetry import stage
from app.extraction.contracts import Rejected, Segment, extract, segments
from app.jobs.service import stop

# Select the latest revision before filtering tombstones so an older message cannot resurface.
CURRENT = """ FROM records t JOIN scopes s ON s.id=t.source JOIN connections c ON c.id=s.connection
JOIN LATERAL (SELECT id,deleted FROM revisions WHERE record=t.id
    ORDER BY event_at DESC,digest DESC LIMIT 1) r ON true
JOIN observations o ON o.revision=r.id AND o.parser=1
WHERE t.org=:org AND t.project=:project AND c.active AND NOT r.deleted
AND t.kind IN ('issue','turn','message','comments')
AND s.error IS DISTINCT FROM 'source_revoked' """


def resolve(w: Workspace, revision: UUID, offset: int) -> Segment | None:
    rows = w.rows(
        "SELECT o.data,t.external " + CURRENT + " AND r.id=:rev", rev=revision
    )
    if not rows:
        return None
    data = rows[0].data
    return next(
        (
            s
            for s in segments(
                str(revision), data["text"], data.get("key", rows[0].external)
            )
            if s.start == offset
        ),
        None,
    )


def read_input(w: Workspace, row: RowMapping) -> Segment | None:
    segment = resolve(w, row.revision, row.offset_start)
    if segment and digest(segment.text) == row.config["input"]:
        return segment
    return None


@dataclass(frozen=True)
class Call:
    segment: Segment
    lane: str
    model: str
    input_price: int
    output_price: int


def end(w: Workspace, row: RowMapping, state: str, error: str | None) -> None:
    w.write(
        """UPDATE jobs SET state=:state,lease=NULL,error=:error,progress=CASE WHEN :state='succeeded' THEN 100 ELSE 0 END
    WHERE id=:id""",
        state=state,
        error=error,
        id=row.id,
    )
    w.write(
        "UPDATE attempts SET finished=now(),code=:code WHERE job=:id AND fence=:fence",
        id=row.id,
        fence=row.fence,
        code=error or state,
    )
    w.audit("extraction." + state, row.id, code=error or state)


def ledger(
    w: Workspace, lane: str, period: object, reserve: int, spent: int = 0
) -> bool:
    tables = [
        ("global_budgets", "", "", ""),
        (
            "budgets",
            "org,project,",
            ":org,:project,",
            " AND org=:org AND project=:project",
        ),
    ]
    args = {"lane": lane, "period": period}
    for name, columns, values, scope in tables:
        w.write(
            f"INSERT INTO {name}({columns}period,lane) VALUES({values}:period,:lane) ON CONFLICT DO NOTHING",
            **args,
        )
        balance = w.required(
            f"SELECT cap-reserved-spent AS available FROM {name} WHERE period=:period AND lane=:lane {scope} FOR UPDATE",
            **args,
        )
        if balance.available < reserve + spent:
            return False
    for name, _, _, scope in tables:
        w.write(
            f"UPDATE {name} SET reserved=reserved+:delta,spent=spent+:actual WHERE period=:period AND lane=:lane {scope}",
            delta=reserve,
            actual=spent,
            **args,
        )
    return True


def execution(w: Workspace, row: RowMapping) -> RowMapping:
    return w.required("SELECT * FROM executions WHERE job=:id FOR UPDATE", id=row.id)


def reserve(w: Workspace, row: RowMapping) -> Call | None:
    e = execution(w, row)
    segment = read_input(w, e)
    if not segment:
        stop(w, row.id, "input_changed")
        return None
    if e.held:
        if e.usage["fence"] == row.fence:
            return None
        end(w, row, "paused", "meter_unknown")
        return None
    lane = e.config["lane"]
    a = b = 1
    if lane == "gpt":
        try:
            a = int(os.getenv("EXTRACTION_INPUT_NANOUSD", "0"))
            b = int(os.getenv("EXTRACTION_OUTPUT_NANOUSD", "0"))
        except ValueError:
            a = b = 0
        if not 0 < min(a, b) <= max(a, b) <= 100000000:
            end(w, row, "paused", "price_unknown")
            return None
    amount = 3000 * a + 800 * b
    period = w.required("SELECT date_trunc('month',now())::date AS month").month
    if not ledger(w, lane, period, amount):
        end(w, row, "paused", "budget_exhausted")
        return None
    has_key = bool(
        os.getenv("OPENAI_API_KEY")
        or (
            os.getenv("MODEL_PROVIDER", "").lower() == "gemini"
            and os.getenv("GEMINI_API_KEY")
        )
    )
    if lane == "gpt" and (
        os.getenv("CI")
        or os.getenv("ALLOW_PAID_EXTRACTION") != "yes"
        or not has_key
        or not os.getenv("EXTRACTION_REDIS_URL")
    ):
        ledger(w, lane, period, -amount)
        end(w, row, "paused", "external_disabled")
        return None
    w.write(
        """UPDATE executions SET held=:amount,period=:period,usage=CAST(:rates AS jsonb) WHERE job=:id""",
        id=row.id,
        amount=amount,
        period=period,
        rates=json.dumps({"fence": row.fence, "input_price": a, "output_price": b}),
    )
    return Call(segment, lane, e.config["model"], a, b)


def infer(call: Call) -> Result | None:
    try:
        provider = Recorded() if call.lane == "mock" else GPT(call.model)
        with stage("inference"):
            return provider.structured(call.segment)
    except Exception:  # noqa: BLE001 - never expose SDK exception payloads
        # Transport exceptions can include private request bodies. Hold the reservation.
        return None


def settle(w: Workspace, row: RowMapping, call: Call, result: Result | None) -> bool:
    e = execution(w, row)
    if (
        result is None
        or not 0 <= result.inputs <= 3000
        or not 0 <= result.outputs <= 800
    ):
        end(w, row, "paused", "meter_unknown")
        return False
    actual = result.inputs * call.input_price + result.outputs * call.output_price
    if not ledger(w, call.lane, e.period, -e.held, actual):
        raise RuntimeError("Accounting mismatch")
    usage = {
        **e.usage,
        "inputs": result.inputs,
        "outputs": result.outputs,
        "reference": result.reference,
        "latency_ms": result.latency_ms,
        "finish": result.finish,
    }
    w.write(
        "UPDATE executions SET held=0,usage=CAST(:usage AS jsonb) WHERE job=:id",
        id=row.id,
        usage=json.dumps(usage),
    )
    if read_input(w, e) != call.segment:
        stop(w, row.id, "input_changed")
        return False
    if result.finish != "stop":
        end(
            w,
            row,
            "paused" if result.finish == "rate_limit" else "failed",
            result.finish,
        )
        return False
    try:
        dependencies = tuple(
            r.key
            for r in w.rows(
                "SELECT o.data->>'key' AS key "
                + CURRENT
                + " AND t.kind='issue' AND r.id<>:revision",
                revision=e.revision,
            )
        )
        owners = tuple(
            r.external
            for r in w.rows(
                """SELECT i.external FROM identities i JOIN mappings m ON m.identity=i.id
        JOIN project_members p ON p.id=m.member JOIN org_members a ON a.id=p.member
        WHERE i.source=:source AND m.valid_from<=now() AND m.valid_to IS NULL AND p.active AND a.active""",
                source=e.source,
            )
        )
        batch = extract(
            call.segment, result.body, owners=owners, dependencies=dependencies
        )
    except Rejected as exc:
        end(w, row, "failed", str(exc))
        return False
    for index, item in enumerate(batch.items):
        w.write(
            """INSERT INTO candidates(org,project,execution,ordinal,body)
        VALUES(:org,:project,:id,:ordinal,CAST(:body AS jsonb))""",
            id=row.id,
            ordinal=index,
            body=item.model_dump_json(),
        )
    end(w, row, "succeeded", None)
    return True
