"""Only fixed stage names, numeric durations and safe outcome codes leave this module."""

import json
import logging
import re
from collections.abc import Iterator
from contextlib import contextmanager
from time import perf_counter
from uuid import UUID, uuid4

from opentelemetry import trace
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator
from prometheus_client import CollectorRegistry, Histogram

LOG = logging.getLogger("memora.telemetry")
STAGES = frozenset(
    (
        "http",
        "outbox",
        "dispatch",
        "worker",
        "retrieval",
        "tool",
        "inference",
        "query",
        "pool",
    )
)
TRACER = TracerProvider().get_tracer("memora")
PROP = TraceContextTextMapPropagator()
REGISTRY = CollectorRegistry()
DURATION = Histogram(
    "memora_stage_seconds",
    "Local process stage duration",
    ["stage", "outcome"],
    registry=REGISTRY,
)
PARENT = re.compile(r"00-[0-9a-f]{32}-[0-9a-f]{16}-0[0-3]")


def current_parent() -> str | None:
    carrier: dict[str, str] = {}
    PROP.inject(carrier)
    return carrier.get("traceparent")


def job_parent(job_trace: UUID) -> str:
    parent = current_parent()
    if parent and parent[3:35] == job_trace.hex:
        return parent
    return f"00-{job_trace.hex}-{uuid4().hex[:16]}-01"


def trace_id() -> UUID:
    return UUID(int=trace.get_current_span().get_span_context().trace_id)


@contextmanager
def stage(name: str, parent: str | None = None) -> Iterator[trace.Span]:
    if name not in STAGES:
        raise ValueError("unknown telemetry stage")
    context = None
    if parent and PARENT.fullmatch(parent):
        context = PROP.extract({"traceparent": parent})
    start = perf_counter()
    with TRACER.start_as_current_span(
        name, context=context, record_exception=False, set_status_on_exception=False
    ) as span:
        outcome = "ok"
        try:
            yield span
            if (
                isinstance(span, ReadableSpan)
                and span.status.status_code == trace.StatusCode.ERROR
            ):
                outcome = "error"
        except Exception as exc:
            outcome = "error"
            if name == "inference" and (
                isinstance(exc, TimeoutError) or type(exc).__name__ == "APITimeoutError"
            ):
                outcome = "provider_timeout"
            span.set_status(trace.StatusCode.ERROR)
            raise
        finally:
            elapsed = perf_counter() - start
            DURATION.labels(name, outcome).observe(elapsed)
            if name not in ("query", "pool"):
                ctx = span.get_span_context()
                LOG.log(
                    logging.INFO if outcome == "ok" else logging.WARNING,
                    json.dumps(
                        {
                            "stage": name,
                            "outcome": outcome,
                            "trace": str(UUID(int=ctx.trace_id)),
                            "span": format(ctx.span_id, "016x"),
                            "duration_ms": round(elapsed * 1000, 2),
                        }
                    ),
                )
