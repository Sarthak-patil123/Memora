"""Bind the authorized set before computing any top-k list."""

import re
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from app.access.service import Workspace
from app.core.telemetry import stage
from app.search.encoder import active_manifest, embed, features
from app.search.index import SOURCES, active, require


class Query(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    query: str = Field(min_length=1, max_length=512, pattern=r"\S")
    k: int = Field(default=5, strict=True, ge=1, le=8)
    as_of: AwareDatetime | None = None


RANK = (
    """WITH allowed AS MATERIALIZED (
SELECT r.id,r.event_at,d.id AS record,d.kind,d.source,c.provider,d.external,r.principal
"""
    + SOURCES
    + """
AND r.event_at<=:at AND NOT EXISTS (SELECT FROM revisions later WHERE later.record=d.id
AND later.event_at>r.event_at AND later.event_at<=:at)
), shared AS NOT MATERIALIZED (
SELECT ch.id,ch.body,ch.start_pos,ch.stop_pos,ch.issue,ch.features,ch.lexical,ch.revision,
a.event_at,a.record,a.kind,a.source,a.provider,a.external,a.principal
FROM allowed a JOIN chunks ch ON ch.revision=a.id
JOIN embeddings e ON e.chunk=ch.id AND e.manifest=:manifest
WHERE ch.org=:org AND ch.project=:project AND ch.generation=:gen
), matches AS (
(SELECT id,'structured' AS lane,1.0 AS score FROM shared WHERE issue=:issue
ORDER BY event_at DESC,revision,start_pos LIMIT 30)
UNION ALL
(SELECT id,'lexical',ts_rank_cd(lexical,websearch_to_tsquery('simple',:query)) AS score
FROM shared WHERE lexical @@ websearch_to_tsquery('simple',:query)
ORDER BY score DESC,event_at DESC,revision,start_pos LIMIT 30)
UNION ALL
(SELECT id,'vector',similarity FROM (
SELECT s.id,s.revision,s.event_at,s.start_pos,search_cosine(e.embedding,CAST(:vec AS real[])) AS similarity
FROM shared s JOIN embeddings e ON e.chunk=s.id WHERE s.features && CAST(:features AS text[])
) ranked WHERE similarity>=0.18
ORDER BY similarity DESC,event_at DESC,revision,start_pos LIMIT 30)
)
SELECT s.id,s.body,s.revision,s.event_at,s.start_pos,s.stop_pos,s.source,s.provider,s.issue,s.kind,s.record,
s.external,s.principal,m.lane,m.score FROM matches m JOIN shared s ON s.id=m.id
ORDER BY lane,score DESC,s.event_at DESC,s.revision,s.start_pos"""
)


def fuse(rows: list[dict[str, Any]], k: int) -> list[dict[str, Any]]:
    scores: dict[UUID, float] = defaultdict(float)
    ranks: dict[str, int] = defaultdict(int)
    hits = {}
    for row in rows:
        lane = row["lane"]
        ranks[lane] += 1
        scores[row["id"]] += 1 / (60 + ranks[lane])
        hits[row["id"]] = {
            key: value for key, value in row.items() if key not in ("lane", "score")
        }
    result: list[dict[str, Any]] = []
    for hit in sorted(
        hits.values(),
        key=lambda h: (
            -scores[h["id"]],
            -h["event_at"].timestamp(),
            h["revision"],
            h["start_pos"],
        ),
    ):
        if any(
            x["revision"] == hit["revision"]
            and x["start_pos"] < hit["stop_pos"]
            and x["stop_pos"] > hit["start_pos"]
            for x in result
        ):
            continue
        result.append({**hit, "score": scores[hit["id"]]})
        if len(result) == k:
            break
    return result


@stage("retrieval")
def rank(w: Workspace, query: Query, generation: UUID) -> list[dict[str, Any]]:
    require(w, generation)
    value = " ".join(query.query.split())
    identifiers = set(re.findall(r"\b[A-Z]+-\d+\b", value.upper()))
    try:
        vec = embed(value)
    except (OSError, ValueError) as exc:
        raise HTTPException(503, "Search encoder unavailable") from exc
    return [
        dict(r)
        for r in w.rows(
            RANK,
            gen=generation,
            query=value,
            issue=next(iter(identifiers)) if len(identifiers) == 1 else None,
            vec=vec,
            features=features(value),
            manifest=active_manifest(),
            at=query.as_of or datetime.now(UTC),
        )
    ]


def search(w: Workspace, org: UUID, project: UUID, query: Query) -> dict[str, Any]:
    w.authorize(org, project, "tasks.read")
    generation = active(w)
    if not generation:
        raise HTTPException(503, "Search index unavailable")
    items = fuse(rank(w, query, generation), query.k)
    w.audit("search.read", generation, count=len(items))
    return {"generation": generation, "items": items}
