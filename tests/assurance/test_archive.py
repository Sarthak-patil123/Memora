"""Archive v1. No application module reads the labels."""

import json
from collections import defaultdict
from datetime import date, datetime
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4

from sqlalchemy import text

from app.access.service import Workspace
from app.assistant.answer import Answer, answer
from app.assistant.service import enqueue
from app.core.db import build_engine
from app.handover.service import projection
from app.ingestion.normalize import Observation
from app.ingestion.service import persist
from app.knowledge.service import rebuild
from app.workers.tasks import claim, finish

from .scoring import Case, Prediction, score

ARCHIVE = Path(__file__).parents[1] / "evals" / "archive-v1.json"
ACTOR = UUID(int=21)
CLOSURE = "Resolution is not confirmed in the available records."


def workspace(db):
    return Workspace(db, ACTOR, str(uuid4()))


def instant(day, hour):
    return datetime.fromisoformat(f"{day}T{hour:02}:00:00+00:00")


def prepare(db, project):
    w = workspace(db)
    org = w.create(None, uuid4(), project["project"], None)["id"]
    pid = w.create(org, uuid4(), project["project"], None)["id"]
    member = w.authorize(org, pid, "tasks.read").id
    connection = w.required(
        "INSERT INTO connections(org,provider,scenario) VALUES(:org,'jira','S03') RETURNING id"
    ).id
    source = w.required(
        "INSERT INTO scopes(org,project,connection,selector,last_ok) VALUES(:org,:project,:c,'ARC',now()) RETURNING id",
        c=connection,
    ).id
    artifact = w.required(
        "INSERT INTO artifacts(org,project,source,digest,size) VALUES(:org,:project,:s,'mock',1) RETURNING id",
        s=source,
    ).id
    for key, status, hour, target in project["events"]:
        links = (
            [{"type": {"name": "Blocks"}, "inwardIssue": {"key": target}}]
            if target
            else []
        )
        data = {
            "key": key,
            "title": "Archive task",
            "status": status,
            "text": "",
            "fields": {"issuelinks": links},
        }
        persist(
            w,
            source,
            artifact,
            Observation(
                "issue",
                key,
                instant(project["date"], hour),
                "lead" if key == project["owner"] else None,
                data,
            ),
            data,
        )
    return org, pid, member, source


def labels(kind, expected, rows):
    def find(key, field, value, hour):
        ids = [
            str(r.id)
            for r in rows
            if (r.stable_key, r.field, r.value, r.event_at.hour)
            == (key, field, value, hour)
        ]
        assert len(ids) == 1
        return ids[0]

    output = {}
    if kind == "conflict":
        key = expected[0][0]
        output[f"{key} · status · Unknown|conflicting|11"] = frozenset(
            find(*e) for e in expected
        )
        for e in expected:
            output[f"“{e[2]}”|quoted|11"] = frozenset([find(*e)])
    else:
        for key, field, value, hour in expected:
            output[f"{key} · {field.replace('_', ' ')} · {value}|confirmed|{hour}"] = (
                frozenset([find(key, field, value, hour)])
            )
    return Case(
        kind,
        output,
        frozenset(str(r.id) for r in rows),
        kind in ("missing", "conflict"),
    )


def prediction(result, day):
    claims = {}
    for c in result.claims:
        at = datetime.fromisoformat(c.as_of)
        assert at.date().isoformat() == day
        key = f"{c.text}|{c.label}|{at.hour}"
        assert key not in claims
        claims[key] = tuple(c.citation_ids)
    return Prediction(claims, CLOSURE in result.gaps)


def test_frozen_archive(release_db):
    raw = ARCHIVE.read_bytes()
    assert (
        sha256(raw.replace(b"\r\n", b"\n")).hexdigest()
        == "b58273b9cee8f28e99de92a538cc3909454aac7a287b039f12b9fe88e63f4ecd"
    )
    urls, _ = release_db
    engine, admin = build_engine(urls[3]), build_engine(urls[0])
    lanes = defaultdict(list)
    transfers = facts = 0
    for project in json.loads(raw):
        with engine.begin() as db:
            org, pid, member, source = prepare(db, project)
        with admin.begin() as db:
            db.execute(
                text("""INSERT INTO mappings(org,project,source,identity,member,verified_by)
            SELECT org,project,source,id,:member,:actor FROM identities WHERE source=:source"""),
                {"source": source, "member": member, "actor": ACTOR},
            )
        with engine.begin() as db:
            w = workspace(db)
            w.authorize(org, pid, "tasks.read", lock=True)
            rebuild(w)
            # This independent oracle includes only the frozen project source.
            rows = w.rows(
                """SELECT a.id,a.field,a.value,a.event_at,e.stable_key FROM assertions a
            JOIN entities e ON e.id=a.entity JOIN evidence x ON x.id=a.evidence JOIN revisions r ON r.id=x.revision WHERE r.source=:s""",
                s=source,
            )
            for key, status, hour, _ in project["events"]:
                assert any(
                    (r.stable_key, r.field, r.value, r.event_at.hour)
                    == (key, "status", status, hour)
                    for r in rows
                )
                facts += 1
            for mode in project["transfers"]:
                t = SimpleNamespace(
                    kind=mode,
                    outgoing=member,
                    incoming=None,
                    starts=date(2027, 1, 1),
                    ends=date(2027, 1, 7) if mode == "temporary" else None,
                )
                sections = projection(w, t)["sections"]
                assert len(sections) == 16 and all(sections.values())
                duties = sections["Responsibilities"]
                assert (
                    len(duties) == 1
                    and duties[0]["text"] == f"{project['owner']} / owner: {member}"
                )
                assert (
                    duties[0]["citations"] and sections["Dependencies"][0]["citations"]
                )
                transfers += 1
            for kind, q, hour, expected in project["questions"]:
                at = instant(project["date"], hour) if hour else None
                case = labels(
                    kind, expected, [r for r in rows if not at or r.event_at <= at]
                )
                fixed = answer(w, q, None, at)
                lanes[kind].append((case, prediction(fixed, project["date"])))
                if kind == "multi-hop":
                    thread = w.required(
                        "INSERT INTO conversations(org,project,owner,title) VALUES(:org,:project,:actor,'Trial') RETURNING id"
                    ).id
                    job = enqueue(
                        w, org, pid, thread, uuid4(), json.dumps({"question": q})
                    )["id"]
                    graph_case = case
                    unresolved = expected[-1][2] not in {"Closed", "Done", "Resolved"}
        ticket = claim(engine, job)
        assert ticket and ticket.investigation and finish(engine, ticket)
        with engine.begin() as db:
            w = workspace(db)
            w.authorize(org, pid, "tasks.read")
            result = Answer.model_validate(
                w.required(
                    "SELECT body FROM messages WHERE job=:j AND role='answer'", j=job
                ).body
            )
            assert (CLOSURE in result.gaps) == unresolved
            lanes["graph"].append((graph_case, prediction(result, project["date"])))
    engine.dispose()
    admin.dispose()
    results = {kind: score(run) for kind, run in lanes.items()}
    print(
        "Archive",
        json.dumps(results, sort_keys=True),
        "facts",
        facts,
        "transfers",
        transfers,
    )
    assert facts == 100 and transfers == 30
    assert results["graph"]["complete"] == 20
    for kind in ("status", "historical", "missing", "conflict"):
        assert results[kind]["correct"] == 20
