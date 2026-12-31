"""Read operational state from durable project records, never from request labels."""

from typing import Any
from uuid import UUID

from prometheus_client import CollectorRegistry, Gauge, generate_latest

from app.access.service import Workspace
from app.jobs.service import visible


def snapshot(w: Workspace, org: UUID, project: UUID) -> dict[str, Any]:
    w.authorize(org, project, "jobs.operate")
    metrics = dict(
        w.required("""SELECT
    count(*) FILTER(WHERE state='queued') AS queued,
    count(*) FILTER(WHERE state='retry_wait') AS retry_wait,
    coalesce(max(extract(epoch FROM now()-created_at)) FILTER(WHERE state='queued'),0)::bigint AS oldest_queued_seconds,
    count(*) FILTER(WHERE state='running') AS running,
    count(*) FILTER(WHERE state='paused') AS paused,
    count(*) FILTER(WHERE state='paused' AND error='meter_unknown') AS unknown_meters,
    count(*) FILTER(WHERE state='failed') AS failed,
    count(*) FILTER(WHERE state='running' AND lease<=now()) AS expired_leases,
    coalesce(sum(generation),0)::bigint AS redeliveries
    FROM jobs WHERE kind<>'ask' OR actor=:actor""")
    )
    metrics.update(
        w.required("""SELECT count(*) AS unpublished,
    coalesce(max(greatest(0,extract(epoch FROM now()-o.due))),0)::bigint AS oldest_due_seconds,
    coalesce(sum(o.failures),0)::bigint AS pending_publish_failures
    FROM outbox o JOIN jobs j ON j.id=o.job
    WHERE o.sent IS NULL AND (j.kind<>'ask' OR j.actor=:actor)""")
    )
    metrics.update(
        w.required("""SELECT count(*) FILTER(WHERE code='lease_expired') AS lease_repairs,
    count(*) FILTER(WHERE finished>=now()-interval '10 minutes' AND state IN ('succeeded','failed') AND a.fence=j.fence) AS recent_finished,
    count(*) FILTER(WHERE finished>=now()-interval '10 minutes' AND state='failed' AND a.fence=j.fence) AS recent_failed
    FROM attempts a JOIN jobs j ON j.id=a.job WHERE j.kind<>'ask' OR j.actor=:actor""")
    )
    metrics.update(
        w.required("""SELECT count(*) FILTER(WHERE held>0) AS held_executions,
    count(*) FILTER(WHERE usage ? 'inputs') AS metered_executions,
    count(*) FILTER(WHERE usage ? 'fence') AS reserved_executions,
    coalesce(sum((usage->>'inputs')::bigint),0)::bigint AS input_tokens,
    coalesce(sum((usage->>'outputs')::bigint),0)::bigint AS output_tokens,
    coalesce(percentile_disc(0.95) WITHIN GROUP (ORDER BY (usage->>'latency_ms')::int),0) AS provider_p95_ms
    FROM executions""")
    )
    metrics.update(
        w.required("""SELECT count(*) FILTER(WHERE last_ok IS NULL OR error IS NOT NULL OR last_ok<now()-interval '24 hours') AS stale_sources,
    coalesce(max(extract(epoch FROM now()-last_ok)),0)::bigint AS source_lag_seconds
    FROM scopes s JOIN connections c ON c.id=s.connection WHERE c.active""")
    )
    for lane in ("mock", "gpt"):
        budget = w.required(
            """SELECT coalesce(sum(cap),0)::bigint AS cap,coalesce(sum(reserved),0)::bigint AS reserved,
        coalesce(sum(spent),0)::bigint AS spent FROM budgets WHERE lane=:lane AND period=date_trunc('month',now())::date""",
            lane=lane,
        )
        for field in ("cap", "reserved", "spent"):
            metrics[f"{lane}_{field}"] = budget[field]
    alerts = []
    if metrics["oldest_due_seconds"] > 300:
        alerts.append("backlog")
    if metrics["oldest_queued_seconds"] > 300:
        alerts.append("queue_delay")
    if metrics["expired_leases"]:
        alerts.append("lease_expired")
    if (
        metrics["recent_finished"] >= 20
        and metrics["recent_failed"] * 20 > metrics["recent_finished"]
    ):
        alerts.append("failures")
    if metrics["stale_sources"]:
        alerts.append("source_stale")
    if metrics["unknown_meters"]:
        alerts.append("check_meter")
    for lane in ("mock", "gpt"):
        cap = metrics[lane + "_cap"]
        if (
            cap
            and (metrics[lane + "_reserved"] + metrics[lane + "_spent"]) * 5 >= cap * 4
        ):
            alerts.append(lane + "_budget")
    return {"metrics": metrics, "alerts": alerts}


def render(w: Workspace, org: UUID, project: UUID) -> bytes:
    values = snapshot(w, org, project)["metrics"]
    registry = CollectorRegistry()
    for name, value in values.items():
        Gauge("memora_" + name, name.replace("_", " "), registry=registry).set(value)
    return generate_latest(registry)


def trace(w: Workspace, org: UUID, project: UUID, job: UUID) -> dict[str, Any]:
    w.authorize(org, project, "jobs.operate")
    row = visible(w, org, project, job)
    events = w.rows(
        "SELECT generation,due,sent,failures,traceparent FROM outbox WHERE job=:job ORDER BY generation",
        job=job,
    )
    attempts = w.rows(
        "SELECT fence,started,finished,traceparent FROM attempts WHERE job=:job ORDER BY fence",
        job=job,
    )
    w.audit("operations.trace", job)
    return {
        "trace": row.trace,
        "state": row.state,
        "outbox": [dict(e) for e in events],
        "attempts": [dict(a) for a in attempts],
    }
