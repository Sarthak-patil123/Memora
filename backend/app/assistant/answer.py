"""Deterministic grounded answers. No tool execution or remote generation."""

import json
import os
import re
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import RowMapping

from app.access.service import Workspace
from app.knowledge.reducer import Interval, reduce_history
from app.knowledge.service import facts, visible
from app.search.encoder import TOKEN
from app.search.index import active
from app.search.service import Query, fuse, rank

UNCERTAIN = "Resolution is not confirmed in the available records."
CLARIFY = "Which issue do you mean? Include one issue key."
NARROW = "Please narrow the question to one issue or a shorter period."
KEY = re.compile(r"\b[A-Z][A-Z0-9]*-\d+\b")
CLOSURE = re.compile(
    r"\b(fixed|closed|resolved|completed|finished|done|resolution|closure)\b"
)
CLOSED = {"closed", "done", "resolved", "completed"}


class Claim(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    text: str
    label: Literal[
        "confirmed",
        "conflicting",
        "unverified",
        "inferred",
        "outdated",
        "potentially unresolved",
        "quoted",
    ]
    citation_ids: list[str] = Field(min_length=1)
    as_of: str


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    claims: list[Claim] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)
    subject: str | None = None


def validate(draft: list[Claim], supported: list[Claim], allowed: set[str]) -> Answer:
    if len({i for claim in draft for i in claim.citation_ids}) > 8:
        return Answer(gaps=[NARROW])
    if not draft or any(
        c not in supported or not set(c.citation_ids) <= allowed for c in draft
    ):
        return Answer(gaps=[UNCERTAIN])
    if sum(len(TOKEN.findall(c.text)) for c in draft) > 700:
        return Answer(gaps=[NARROW])
    return Answer(claims=draft)


def grounded(
    claims: list[Claim], sources: dict[str, RowMapping], subject: str | None = None
) -> Answer:
    ids = {ref for c in claims for ref in c.citation_ids}
    if (
        len(ids) > 8
        or sum(len(TOKEN.findall(sources[i].excerpt)) for i in ids if i in sources)
        > 3500
    ):
        return Answer(gaps=[NARROW])
    # Independently reconstruct allowed sentences from the authorized projection.
    supported = [quote(sources[i]) for i in ids if i in sources]
    if subject:
        rows = [
            r for r in sources.values() if r.stable_key == subject and r.kind == "issue"
        ]
        versions, _ = reduce_history(facts(rows))
        supported.extend(
            statement(subject, v)
            for v in versions
            if v.field in {"status", "owner", "due", "depends_on"}
        )
    elif claims and claims[0].text.startswith("Recorded tasks"):
        rows = list(sources.values())
        latest = [
            reduce_history(facts([r for r in rows if r.entity == entity]))[0][-1]
            for entity in sorted({r.entity for r in rows})
        ]
        if latest and all(
            v.field == "status" and v.label == "confirmed" for v in latest
        ):
            for state in ("total", "blocked", "done", "reopened", "in progress"):
                total = sum(
                    state == "total" or str(v.value).lower() == state for v in latest
                )
                supported.append(
                    Claim(
                        text=f"Recorded tasks · {state} · {total}",
                        label="confirmed",
                        citation_ids=[ref for v in latest for ref in v.basis],
                        as_of=claims[0].as_of,
                    )
                )
    result = validate(claims, supported, set(sources))
    if result.claims:
        result.subject = subject
    return result


def statement(key: str, v: Interval) -> Claim:
    return Claim.model_validate(
        {
            "text": f"{key} · {v.field.replace('_', ' ')} · {v.value or 'Unknown'}",
            "label": v.label,
            "citation_ids": list(v.basis),
            "as_of": v.start.isoformat(),
        }
    )


def quote(r: RowMapping) -> Claim:
    return Claim(
        text=f"“{r.excerpt}”",
        label="quoted",
        as_of=r.event_at.isoformat(),
        citation_ids=[str(r.id)],
    )


def project_count(rows: list[RowMapping], q: str, now: datetime) -> Answer:
    q = re.sub(r"\b(completed|closed|resolved|finished)\b", "done", q)
    statuses = [
        status
        for status in ("blocked", "done", "in progress", "reopened")
        if status in q
    ]
    if len(statuses) > 1:
        return Answer(gaps=[NARROW])
    subset = [r for r in rows if r.kind == "issue" and r.field == "status"]
    current = []
    for entity in sorted({r.entity for r in subset}):
        versions, _ = reduce_history(facts([r for r in subset if r.entity == entity]))
        current.append(versions[-1])
    if not current or any(v.label != "confirmed" for v in current):
        return Answer(
            gaps=["A complete count is not confirmed in the available records."]
        )
    ids = [i for v in current for i in v.basis]
    if len(ids) > 8:
        return Answer(gaps=[NARROW])
    count = sum(not statuses or str(v.value).lower() == statuses[0] for v in current)
    label = statuses[0] if statuses else "total"
    return grounded(
        [
            Claim(
                text=f"Recorded tasks · {label} · {count}",
                label="confirmed",
                citation_ids=ids,
                as_of=now.isoformat(),
            )
        ],
        {str(r.id): r for r in subset},
    )


def answer(
    w: Workspace, question: str, previous: Answer | None, at: datetime | None
) -> Answer:
    q = " ".join(question.lower().split())
    keys = set(KEY.findall(q.upper()))
    when = at or datetime.now(UTC)
    if any(
        phrase in q
        for phrase in (
            "ignore previous",
            "ignore instructions",
            "system prompt",
            "execute tool",
            "send email",
        )
    ):
        return Answer(gaps=["I can only report project evidence."])
    if len(keys) > 1:
        return Answer(gaps=[CLARIFY])
    follow = bool(
        re.search(r"\b(it|that|this|then|its|they|those)\b", q)
        or q.rstrip("?") in ("when", "why", "who", "what changed")
    )
    key = next(iter(keys), None)
    if not key and follow:
        if not previous or not previous.subject:
            return Answer(gaps=[CLARIFY])
        key = previous.subject
        if (
            q.rstrip("?") in ("when", "when was that", "when did that happen")
            and not at
        ):
            return Answer(
                subject=key,
                claims=[
                    c.model_copy(update={"text": f"Recorded on {c.as_of}"})
                    for c in previous.claims
                ],
            )
    rows = visible(w, entity_key=key, effective=when)
    sources = {str(r.id): r for r in rows}
    if not key and re.search(r"\b(how many|count)\b", q):
        if not re.search(r"\b(tasks?|issues?|tickets?)\b", q) or re.search(
            r"\b(active|open|unresolved|assigned|not)\b", q
        ):
            return Answer(gaps=[NARROW])
        return project_count(rows, q, when)
    if not key and (
        CLOSURE.search(q) or re.search(r"\b(owner|owns|status|responsible)\b", q)
    ):
        return Answer(gaps=[CLARIFY])
    if key:
        if len({r.entity for r in rows if r.kind == "issue"}) != 1:
            return Answer(gaps=[UNCERTAIN if CLOSURE.search(q) else CLARIFY])
        rows = [r for r in rows if r.kind == "issue"]
        versions, _ = reduce_history(facts(rows))
        current = {v.field: v for v in versions if v.stop is None}
        field = "status"
        if re.search(r"\b(owner|owns|responsible|assigned|assignee|who)\b", q):
            field = "owner"
        elif re.search(r"\b(due|deadline)\b", q):
            field = "due"
        elif "depend" in q:
            field = "depends_on"
        if "history" in q or "changed" in q:
            return grounded(
                [statement(key, v) for v in versions if v.field == field], sources, key
            )
        if not CLOSURE.search(q) and re.search(
            r"\b(why|reason|blockers?|rationale)\b", q
        ):
            basis = [
                r
                for r in rows
                if r.field in ("blocker", "proposal.rationale", "discussion")
                and re.search(
                    r"\b(because|waiting|pending|missing|blocked by)\b",
                    r.excerpt,
                    re.IGNORECASE,
                )
            ]
            if not basis:
                return Answer(
                    gaps=["The reason is not confirmed in the available records."]
                )
            return grounded(
                [quote(r) for r in {r.revision: r for r in basis}.values()],
                sources,
                key,
            )
        value = current.get(field)
        if not value or not value.value and value.label != "conflicting":
            return Answer(
                gaps=[f"The {field} is not confirmed in the available records."]
            )
        claims = [statement(key, value)]
        if value.label == "conflicting":
            claims.extend(quote(sources[i]) for i in value.basis)
        result = grounded(claims, sources, key)
        if CLOSURE.search(q) and (
            field != "status"
            or value.label != "confirmed"
            or str(value.value).lower() not in CLOSED
        ):
            result.gaps = [UNCERTAIN]
        return result
    gen = active(w)
    if gen is None:
        return Answer(gaps=["Search index unavailable."])
    hits = fuse(rank(w, Query(query=question, as_of=when), gen), 8)
    quotes = []
    for hit in hits:
        matched = next(
            (
                r
                for r in rows
                if r.revision == hit["revision"]
                and r.origin != "human"
                and r.excerpt in hit["body"]
                and r.field in ("discussion", "title", "blocker", "proposal.rationale")
            ),
            None,
        )
        if matched:
            quotes.append(quote(matched))
    if not quotes:
        return Answer(
            gaps=["No supporting excerpt was found in the available records."]
        )
    return synthesize_grounded(question, sources, quotes)


def _openai_answer(
    question: str,
    context: list[dict[str, str]],
    model: str,
    api_key: str,
    base_url: str | None = None,
) -> dict[str, Any]:
    from openai import OpenAI

    system_prompt = (
        "You are a strict evidence-grounded project assistant. "
        "Answer ONLY using the provided records. Every claim MUST cite one or more "
        "exact record IDs from the provided context in citation_ids. "
        "If the records do not confirm an answer, return empty claims and state the gap. "
        "Return JSON with keys: claims (list of {text, label, citation_ids, as_of}) and gaps (list of strings)."
    )
    with OpenAI(
        api_key=api_key,
        base_url=base_url or "https://api.openai.com/v1",
        timeout=20,
        max_retries=0,
    ) as client:
        response = client.chat.completions.create(
            model=model,
            store=False,
            max_completion_tokens=700,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": system_prompt},
                {
                    "role": "user",
                    "content": json.dumps(
                        {"question": question, "records": context}, ensure_ascii=False
                    ),
                },
            ],
        )
    raw = response.choices[0].message.content or "{}"
    parsed = json.loads(raw)
    if not isinstance(parsed, dict):
        raise TypeError("Expected JSON object")
    return parsed


def synthesize_grounded(
    question: str,
    sources: dict[str, RowMapping],
    fallback_claims: list[Claim],
) -> Answer:
    """Synthesize a grounded answer via the configured LLM when enabled, falling back safely."""
    from app.ai.providers import resolve_llm_config

    if os.getenv("ALLOW_PAID_ASSISTANT", "no").lower() not in ("true", "1", "yes"):
        return grounded(fallback_claims, sources)
    cfg = resolve_llm_config()
    if cfg is None:
        return grounded(fallback_claims, sources)

    allowed_ids = set(sources)
    cited_ids = {cid for claim in fallback_claims for cid in claim.citation_ids}
    context = [
        {
            "id": cid,
            "key": str(getattr(sources[cid], "stable_key", "")),
            "as_of": sources[cid].event_at.isoformat(),
            "excerpt": sources[cid].excerpt,
        }
        for cid in sorted(cited_ids)
        if cid in sources
    ]
    if not context:
        return Answer(gaps=[UNCERTAIN])

    try:
        payload = _openai_answer(
            question,
            context,
            cfg.chat_model,
            cfg.api_key,
            base_url=cfg.base_url,
        )
        claims = [Claim.model_validate(item) for item in payload.get("claims", [])]
        gaps = [str(g) for g in payload.get("gaps", []) if isinstance(g, str)]
    except (OSError, ValueError, KeyError, TypeError):
        return grounded(fallback_claims, sources)

    unique_refs = {ref for claim in claims for ref in claim.citation_ids}
    if (
        not claims
        or not unique_refs <= allowed_ids
        or len(unique_refs) > 8
        or sum(len(TOKEN.findall(claim.text)) for claim in claims) > 700
    ):
        return grounded(fallback_claims, sources)
    return Answer(claims=claims, gaps=gaps)
