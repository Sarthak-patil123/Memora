"""Provisional offline retrieval labels, evaluated against both SQL generations."""

from datetime import UTC, datetime
from math import log2
from pathlib import Path
from statistics import mean
from uuid import UUID, uuid4

from sqlalchemy import text

from app.access.service import Workspace
from app.core.db import build_engine
from app.ingestion.normalize import Observation
from app.ingestion.service import persist
from app.search.index import activate, active, build_shadow, update_index
from app.search.service import Query, fuse, rank, search


def test_rankings(databases):
    engine = build_engine(databases[3])
    try:
        with engine.connect() as db:
            w = Workspace(db, UUID(int=21), str(uuid4()))
            org, project = UUID(int=1), UUID(int=11)
            w.authorize(org, project, "tasks.read", lock=True)
            cid = w.required(
                "INSERT INTO connections(org,provider,scenario) VALUES(:org,'jira','S03') RETURNING id"
            ).id
            source = w.required(
                "INSERT INTO scopes(org,project,connection,selector) VALUES(:org,:project,:c,'PAY') RETURNING id",
                c=cid,
            ).id
            artifact = w.required(
                "INSERT INTO artifacts(org,project,source,digest,size) VALUES(:org,:project,:s,'synthetic',1) RETURNING id",
                s=source,
            ).id
            gold = []
            for group, line in enumerate(
                Path(__file__).with_name("gold.txt").read_text().splitlines()
            ):
                category, queries, *docs = line.split("|")
                expected = set()
                if docs:
                    for pos, body in enumerate(docs[0].split(";")):
                        key = f"PAY-{100 + group * 5 + pos}"
                        expected.add(key)
                        item = Observation(
                            "issue",
                            key,
                            datetime(2024, 1, 1, tzinfo=UTC),
                            None,
                            {"key": key, "text": body},
                        )
                        persist(w, source, artifact, item, item.data)
                gold.extend((category, q, expected) for q in queries.split(";"))
            assert len(gold) == 100
            update_index(w)
            original = active(w)
            shadow = build_shadow(w)
            assert original
            for gen in (original, shadow):
                scores = []
                empty = 0
                lanes = {name: [] for name in ("structured", "lexical", "vector")}
                for category, q, expected in gold:
                    rows = rank(w, Query(query=q), gen)
                    hits = fuse(rows, 5)
                    if category == "missing":
                        empty += int(not hits)
                        continue
                    for lane, values in lanes.items():
                        values.append(
                            len(
                                expected.intersection(
                                    [r["issue"] for r in rows if r["lane"] == lane][:5]
                                )
                            )
                            / 5
                        )
                    relevance = [int(h["issue"] in expected) for h in hits]
                    rr = 1 / (1 + relevance.index(1)) if any(relevance) else 0
                    ndcg = sum(v / log2(i + 2) for i, v in enumerate(relevance)) / sum(
                        1 / log2(i + 2) for i in range(5)
                    )
                    scores.append((sum(relevance) / 5, rr, ndcg))
                recall, mrr, ndcg = map(mean, zip(*scores, strict=True))
                print(
                    "gold",
                    recall,
                    mrr,
                    ndcg,
                    "empty",
                    empty,
                    "of 20",
                    {lane: mean(values) for lane, values in lanes.items()},
                )
                assert empty == 20
                assert recall >= 0.85 and mrr >= 0.8 and ndcg >= 0.85
            for condition in (
                "issue='PAY-101'",
                "lexical @@ plainto_tsquery('simple','checkout')",
            ):
                plan = db.execute(
                    text(
                        "EXPLAIN (ANALYZE,BUFFERS) SELECT id FROM chunks WHERE org=:org AND project=:project AND generation=:g AND "
                        + condition
                    ),
                    {"org": org, "project": project, "g": original},
                )
                print("plan", [r[0].strip() for r in plan if "Scan" in r[0]])
            activate(w, shadow, original)
            assert (
                search(w, org, project, Query(query="PAY-101"))["items"][0]["issue"]
                == "PAY-101"
            )
            activate(w, original, shadow)
            import pytest
            from fastapi import HTTPException

            retired = w.required(
                "INSERT INTO search_generations(org,project,manifest) VALUES(:org,:project,'retired') RETURNING id"
            ).id
            with pytest.raises(HTTPException) as error:
                rank(w, Query(query="PAY-101"), retired)
            assert error.value.status_code == 503
            changed = Observation(
                "issue",
                "PAY-101",
                datetime(2024, 2, 1, tzinfo=UTC),
                None,
                {"key": "PAY-101", "text": "Reopened"},
            )
            persist(w, source, artifact, changed, changed.data)
            update_index(w)
            with pytest.raises(HTTPException) as error:
                activate(w, shadow, original)
            assert error.value.status_code == 409
            deleted = Observation(
                "issue", "PAY-101", datetime(2024, 3, 1, tzinfo=UTC), None, {}, True
            )
            persist(w, source, artifact, deleted, {"deleted": True})
            for gen in (original, shadow):
                assert not rank(w, Query(query="PAY-101"), gen)
            w.write("UPDATE connections SET active=false WHERE id=:id", id=cid)
            for gen in (original, shadow, build_shadow(w)):
                assert not rank(w, Query(query="PAY-101"), gen)
    finally:
        engine.dispose()
