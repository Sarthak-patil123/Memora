from uuid import uuid4

import fakeredis
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.main import create_app

ROOT = "/api/v1/orgs"
BASE = "https://localhost:5173"


@pytest.fixture
def workspace(databases, tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", databases[1])
    monkeypatch.setenv("AUTH_DATABASE_URL", databases[2])
    monkeypatch.setenv("ACCESS_DATABASE_URL", databases[3])
    monkeypatch.setenv("REDIS_URL", "redis://localhost")
    monkeypatch.setenv("MAILBOX", str(tmp_path))
    app = create_app()
    with TestClient(app, base_url=BASE, headers={"Origin": BASE}) as client:
        app.state.auth.cache = fakeredis.FakeRedis()

        def identity():
            data = {
                "email": f"{uuid4().hex}@example.org",
                "password": "Workspace meadow under stars",
            }
            assert client.post("/api/v1/auth/register", json=data).status_code == 202
            letter = next(tmp_path.glob("verify-*"))
            code = letter.read_text().splitlines()[-1]
            letter.unlink()
            assert (
                client.post("/api/v1/auth/verify", json={"challenge": code}).status_code
                == 204
            )
            jwt = client.post("/api/v1/auth/login", json=data).json()["access_token"]
            headers = {"Authorization": "Bearer " + jwt}
            result = client.get(ROOT, headers=headers)
            assert result.status_code == 200
            return result.json()["actor"], headers

        yield client, identity


def create(client, h, path=ROOT, key=None, name="Example"):
    result = client.post(
        path, headers={**h, "Idempotency-Key": key or str(uuid4())}, json={"name": name}
    )
    assert result.status_code == 201, result.text
    return path + "/" + result.json()["id"]


def change(c, h, path, user, role, active=True, version=0):
    return c.put(
        path + "/members/" + user,
        json={"role": role, "active": active},
        headers={**h, "If-Match": str(version)},
    )


def test_job_scope(workspace):
    c, identity = workspace
    _, owner = identity()
    user, member = identity()
    org = create(c, owner)
    project = create(c, owner, org + "/projects")
    other = create(c, owner, org + "/projects")
    assert change(c, owner, org, user, "member").status_code == 200
    assert change(c, owner, project, user, "member").status_code == 200
    jobs = project + "/jobs"
    headers = {**owner, "Idempotency-Key": str(uuid4())}
    response = c.post(jobs + "/probe", headers=headers, json={})
    assert response.status_code == 202
    jid = response.json()["id"]
    assert c.post(jobs + "/probe", headers=headers, json={}).json()["id"] == jid
    path = jobs + "/" + jid
    assert c.get(path, headers=member).status_code == 404
    assert c.get(jobs, headers=member).json()["items"] == []
    assert c.get(other + "/jobs/" + jid, headers=owner).status_code == 404
    assert c.post(path + "/cancel", headers=owner).json()["state"] == "cancelled"
    headers["Idempotency-Key"] = str(uuid4())
    replay = c.post(path + "/replay", headers=headers, json={"reason": "Retry"})
    assert replay.json()["replay_of"] == jid
    assert (
        c.post(jobs + "/" + replay.json()["id"] + "/cancel", headers=owner).status_code
        == 200
    )


def test_access(workspace, admin):
    c, identity = workspace
    creator, h = identity()
    colleague, b = identity()
    org = create(c, h)
    assert change(c, h, org, colleague, "admin").status_code == 200
    first = create(c, h, org + "/projects")
    second = create(c, h, org + "/projects")
    assert c.get(first + "/overview", headers=b).status_code == 404
    assert c.get(org + "/projects", headers=b).json()["items"] == []
    assert change(c, h, first, colleague, "member").status_code == 200
    assert c.get(first + "/overview", headers=b).status_code == 200
    assert c.get(second + "/overview", headers=b).status_code == 404
    assert change(c, b, first, colleague, "owner").status_code == 403
    assert change(c, h, first, colleague, "member", False, 99).status_code == 409
    assert change(c, h, first, colleague, "member", False, 1).status_code == 200
    assert c.get(first + "/overview", headers=b).status_code == 404
    assert change(c, h, first, creator, "member").status_code == 409
    with admin.connect() as db:
        assert (
            db.scalar(
                text("SELECT count(*) FROM audit WHERE project=:p"),
                {"p": first.split("/")[-1]},
            )
            >= 3
        )


def test_bootstrap(workspace):
    c, identity = workspace
    actor, h = identity()
    _, b = identity()
    key = str(uuid4())
    org = create(c, h, key=key)
    assert create(c, h, key=key) == org
    assert create(c, b, key=key) != org
    assert (
        c.post(
            ROOT, headers={**h, "Idempotency-Key": key}, json={"name": "Changed"}
        ).status_code
        == 409
    )

    assert change(c, h, org, actor, "member").status_code == 409
    assert c.get(org + "/members", headers=b).status_code == 404
    assert c.get(ROOT).status_code == 401


def test_source_permissions(workspace):
    c, identity = workspace
    _, h = identity()
    user, b = identity()
    org = create(c, h)
    remote = create(c, b)
    p = create(c, h, org + "/projects")
    sibling = create(c, h, org + "/projects")
    assert change(c, h, org, user, "member").status_code == 200
    assert change(c, h, p, user, "member").status_code == 200

    def post(path, data, headers=h, key=None):
        return c.post(
            path, json=data, headers={**headers, "Idempotency-Key": key or str(uuid4())}
        )

    url = org + "/connections"
    assert post(url, {"provider": "jira"}, b).status_code == 403
    assert post(url, {"provider": "jira", "token": "placeholder"}).status_code == 422
    assert post(url, {"provider": "meet", "scenario": "S25"}).status_code == 422
    assert "S03" in c.get(org + "/simulations", headers=h).json()["meet"]
    key = str(uuid4())
    body = {"provider": "jira", "scenario": "S26"}
    cid = post(url, body, key=key).json()["id"]
    assert post(url, body, key=key).json()["id"] == cid
    assert post(url, {"provider": "jira"}, key=key).status_code == 409
    assert c.get(p + "/catalog", headers=b).status_code == 403
    selector = c.get(p + "/catalog", headers=h).json()["items"][0]["selector"]
    selection = {"connection": cid, "selector": selector}
    assert post(p + "/sources", {**selection, "selector": "unknown"}).status_code == 422
    assert post(p + "/sources", selection, b).status_code == 403
    foreign = post(remote + "/connections", {"provider": "jira"}, b).json()["id"]
    assert post(p + "/sources", {**selection, "connection": foreign}).status_code == 404
    scope = post(p + "/sources", selection).json()["id"]
    assert post(p + "/sources", selection).json()["id"] == scope
    assert len(c.get(p + "/sources", headers=b).json()["items"]) == 1
    assert c.get(sibling + "/sources", headers=h).json()["items"] == []
    preview = "/sources/" + scope + "/preview"
    assert c.get(sibling + preview, headers=h).status_code == 404
    assert c.get(p + preview, headers=b).status_code == 403
    result = c.get(p + preview, headers=h).json()
    assert [e["error"] for e in result["events"]] == ["invalid", "invalid"]
    assert c.delete(url + "/" + cid, headers={**h, "If-Match": "0"}).status_code == 204
    assert c.get(p + preview, headers=h).status_code == 404
    assert c.get(p + "/sources", headers=h).json()["items"] == []
    assert post(url, body).json()["id"] != cid
    assert c.get(p + "/sources", headers=h).json()["items"] == []


def test_service_scope_and_epochs(workspace, databases):
    from uuid import UUID

    from fastapi import HTTPException

    from app.access.service import Workspace
    from app.core.db import build_engine

    c, identity = workspace
    _, h = identity()
    user, b = identity()
    org = create(c, h)
    sibling = create(c, b)
    path = create(c, h, org + "/projects")
    project_id = UUID(path.split("/")[-1])
    other = create(c, b, sibling + "/projects")
    org_id = UUID(org.split("/")[-1])
    assert change(c, h, org, user, "member").status_code == 200
    assert change(c, h, path, user, "reviewer").status_code == 200
    before = c.get(path + "/overview", headers=b).json()
    assert before["role"] == "reviewer"
    assert before["dashboard"] is None and "tasks.read" not in before["capabilities"]
    assert c.get(other + "/overview", headers=b).status_code == 200
    pool = build_engine(databases[3], pool_size=1)
    try:
        with pool.begin() as db:
            service = Workspace(db, UUID(user), str(uuid4()))
            assert (
                service.authorize(org_id, project_id, "project.read").role == "reviewer"
            )
            with pytest.raises(HTTPException) as denied:
                service.authorize(org_id, project_id, "members.manage")
            assert denied.value.status_code == 403
            with pytest.raises(HTTPException) as foreign:
                service.authorize(
                    UUID(sibling.split("/")[-1]), project_id, "project.read"
                )
            assert foreign.value.status_code == 404
        assert change(c, h, path, user, "incoming", True, 1).status_code == 200
        after = c.get(path + "/overview", headers=b).json()
        assert (
            after["epoch"] > before["epoch"]
            and after["org_epoch"] > before["org_epoch"]
        )
        assert not after["manage"]
        assert change(c, h, path, user, "incoming", False, 2).status_code == 200
        with pool.begin() as db:
            service = Workspace(db, UUID(user), str(uuid4()))
            with pytest.raises(HTTPException) as removed:
                service.authorize(org_id, project_id, "project.read")
            assert removed.value.status_code == 404
        assert c.get(other + "/overview", headers=b).status_code == 200
    finally:
        pool.dispose()


def test_delegation_and_org_removal(workspace):
    from datetime import UTC, datetime, timedelta

    c, identity = workspace
    _, h = identity()
    user, b = identity()
    org = create(c, h)
    p = create(c, h, org + "/projects")
    assert change(c, h, org, user, "member").status_code == 200
    assert change(c, h, p, user, "member").status_code == 200
    assert c.get(p + "/members", headers=b).status_code == 403
    url = p + "/grants/" + user
    expiry = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
    assert (
        c.put(url, headers={**h, "If-Match": "1"}, json={"expires": expiry}).status_code
        == 204
    )
    assert c.get(p + "/members", headers=b).status_code == 200
    assert change(c, b, p, user, "owner", True, 2).status_code == 403
    assert c.get(p + "/audit", headers=b).status_code == 403
    assert c.get(p + "/audit", headers=h).status_code == 200
    assert change(c, h, org, user, "member", False, 1).status_code == 200
    assert c.get(p + "/overview", headers=b).status_code == 404
    assert change(c, h, org, user, "member", True, 2).status_code == 200
    assert c.get(p + "/overview", headers=b).status_code == 404
    assert change(c, h, p, user, "member", True, 3).status_code == 200
    assert c.get(p + "/members", headers=b).status_code == 403


def test_concurrent_edits(workspace):
    from concurrent.futures import ThreadPoolExecutor

    c, identity = workspace
    _, h = identity()
    user, b = identity()
    org = create(c, h)
    p = create(c, h, org + "/projects")
    assert change(c, h, org, user, "member").status_code == 200

    def assign(role):
        return change(c, h, p, user, role).status_code

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(assign, ["member", "reviewer"])) == [200, 409]
    assert c.get(p + "/overview", headers=b).status_code == 200
    assert (
        c.request(
            "DELETE",
            "/api/v1/auth/account",
            headers=h,
            json={"current": "Workspace meadow under stars"},
        ).status_code
        == 409
    )


def test_import_replay(workspace, databases, tmp_path, monkeypatch, admin):
    from uuid import UUID

    from app.core.db import build_engine
    from app.workers.tasks import claim, finish

    monkeypatch.setenv("ARTIFACT_ROOT", str(tmp_path))
    c, identity = workspace
    _, h = identity()
    _, other = identity()
    org = create(c, h)
    p = create(c, h, org + "/projects")
    sibling = create(c, h, org + "/projects")

    def post(path, data, key=None):
        return c.post(
            path, json=data, headers={**h, "Idempotency-Key": key or str(uuid4())}
        )

    connection = post(
        org + "/connections", {"provider": "jira", "scenario": "S04"}
    ).json()["id"]
    source = post(p + "/sources", {"connection": connection, "selector": "PAY"}).json()[
        "id"
    ]
    body = {"source": source, "mode": "full"}
    assert post(sibling + "/syncs", body).status_code == 404
    engine = build_engine(databases[3])
    snapshots = []
    for _ in range(2):
        key = str(uuid4())
        result = post(p + "/syncs", body, key)
        assert result.status_code == 202, result.text
        jid = result.json()["id"]
        assert post(p + "/syncs", body, key).json()["id"] == jid
        for _page in range(3):
            ticket = claim(engine, UUID(jid))
            if not snapshots and _page == 0:
                with monkeypatch.context() as patch:

                    def crash(*args):
                        raise RuntimeError("interrupted page")

                    patch.setattr("app.ingestion.service.publish_intent", crash)
                    with pytest.raises(RuntimeError, match="interrupted page"):
                        finish(engine, ticket)
                with admin.connect() as db:
                    assert (
                        db.scalar(
                            text("SELECT position FROM jobs WHERE id=:id"), {"id": jid}
                        )
                        == 0
                    )
                    assert (
                        db.scalar(
                            text("SELECT count(*) FROM revisions WHERE source=:s"),
                            {"s": source},
                        )
                        == 0
                    )
            assert ticket and finish(engine, ticket)
            assert not finish(engine, ticket)
        assert c.get(p + "/jobs/" + jid, headers=h).json()["state"] == "succeeded"
        snapshots.append(c.get(p + "/tasks", headers=h).json()["items"])
    engine.dispose()
    assert snapshots[0] == snapshots[1]
    assert all(t["member"] is None for t in snapshots[0])
    with admin.begin() as db:
        member = db.scalar(
            text("""INSERT INTO mappings(org,project,source,identity,member,verified_by)
        SELECT i.org,i.project,i.source,i.id,p.id,m.user_id FROM identities i
        JOIN project_members p ON p.project=i.project JOIN org_members m ON m.id=p.member
        WHERE i.source=:s AND i.external='a1' RETURNING member"""),
            {"s": source},
        )
        db.execute(
            text(
                "UPDATE outbox SET sent=now() WHERE job IN (SELECT id FROM jobs WHERE source=:s)"
            ),
            {"s": source},
        )
    assigned = c.get(p + "/timeline", params={"member": str(member)}, headers=h).json()[
        "items"
    ]
    assert len(assigned) == 1 and assigned[0]["key"] == "PAY-1"
    before = c.get(
        p + "/timeline",
        params={"member": str(member), "known_at": assigned[0]["recorded"]},
        headers=h,
    )
    assert before.json()["items"] == []
    assert assigned[0]["current"]["depends_on"]["value"] == "PAY-2"
    mapped = c.get(p + "/tasks", headers=h).json()["items"]
    assert {t["assignee"]: t["member"] for t in mapped} == {
        "a1": str(member),
        "a2": None,
    }
    assert sorted(t["revisions"] for t in snapshots[0]) == [1, 2]
    query = {"query": "PAY-1"}
    path = p + "/search"
    result = post(path, query)
    assert result.status_code == 200, result.text
    first = result.json()
    assert first["items"][0]["issue"] == "PAY-1"
    assert "Done" in first["items"][0]["body"]
    earlier = post(path, {**query, "as_of": "2026-12-01T09:02:00Z"}).json()
    assert "Blocked" in earlier["items"][0]["body"]
    assert post(path, {"query": "  "}).status_code == 422
    assert post(sibling + "/search", query).status_code == 503
    assert c.post(path, json=query, headers=other).status_code == 404
    assert c.post(path, json=query).status_code == 401
    assert post(path, {"query": "credentials"}).json()["items"]
    old = first["generation"]
    key = str(uuid4())
    shadow = post(path + "/build", {}, key).json()["id"]
    assert post(path + "/build", {}, key).json()["id"] == shadow
    compared = post(path + "/compare/" + shadow, query).json()
    assert [r["revision"] for r in compared["active"]] == [
        r["revision"] for r in compared["shadow"]
    ]
    assert (
        post(path + "/activate", {"expected": old, "generation": shadow}).status_code
        == 200
    )
    assert (
        post(path + "/activate", {"expected": old, "generation": shadow}).status_code
        == 409
    )
    assert (
        post(path + "/activate", {"expected": shadow, "generation": old}).status_code
        == 200
    )
    assert (
        post(
            sibling + "/search/activate", {"expected": None, "generation": old}
        ).status_code
        == 404
    )
    assert (
        c.delete(
            org + "/connections/" + connection, headers={**h, "If-Match": "0"}
        ).status_code
        == 204
    )
    assert post(path, query).json()["items"] == []
    assert post(path + "/compare/" + shadow, query).json() == {
        "active": [],
        "shadow": [],
    }
    assert c.get(sibling + "/tasks", headers=h).json()["items"] == []
    assert c.get(p + "/tasks", headers=other).status_code in (403, 404)


@pytest.mark.parametrize(
    ("scenario", "expected", "pages"),
    [
        ("S07", "Reopened", 3),
        ("S24", "Blocked", 3),
        ("S25", "Blocked", 5),
        ("S26", None, 1),
    ],
)
def test_sync_recovery(
    workspace, databases, tmp_path, monkeypatch, admin, scenario, expected, pages
):
    from concurrent.futures import ThreadPoolExecutor
    from uuid import UUID

    from app.core.db import build_engine
    from app.workers.tasks import claim, finish, sweep

    monkeypatch.setenv("ARTIFACT_ROOT", str(tmp_path))
    c, identity = workspace
    _, h = identity()
    org = create(c, h)
    p = create(c, h, org + "/projects")

    def post(path, data):
        return c.post(
            path, json=data, headers={**h, "Idempotency-Key": str(uuid4())}
        ).json()["id"]

    connection = post(org + "/connections", {"provider": "jira", "scenario": scenario})
    source = post(p + "/sources", {"connection": connection, "selector": "PAY"})
    jid = UUID(post(p + "/syncs", {"source": source, "mode": "full"}))
    engine = build_engine(databases[3])
    try:
        for index in range(pages):
            ticket = claim(engine, jid)
            assert ticket
            if scenario == "S24":
                with ThreadPoolExecutor(2) as pool:
                    assert sorted(
                        pool.map(
                            lambda ticket: finish(engine, ticket), [ticket, ticket]
                        )
                    ) == [False, True]
            else:
                finish(engine, ticket)
            if scenario == "S07" and index == 0:
                recorded = c.get(p + "/timeline", headers=h).json()["items"][0][
                    "recorded"
                ]
            if scenario == "S25" and index < 3:
                with admin.begin() as db:
                    assert (
                        db.scalar(
                            text(
                                "UPDATE jobs SET next_at=now() WHERE id=:id AND state='retry_wait' RETURNING position"
                            ),
                            {"id": jid},
                        )
                        == 0
                    )
                sweep(engine)
        tasks = c.get(p + "/tasks", headers=h).json()["items"]
        if scenario == "S07":
            at = {"as_of": "2026-12-01T09:09:00Z"}

            def history(params):
                return c.get(p + "/timeline", params=params, headers=h).json()["items"]

            assert history({**at, "known_at": recorded}) == []
            assert history(at)[0]["current"]["status"]["value"] == "Done"
            assert (
                history({"as_of": "2026-12-01T09:10:00Z"})[0]["current"]["status"][
                    "value"
                ]
                == "Reopened"
            )
        health = c.get(p + "/sources", headers=h).json()["items"][0]
        if expected:
            assert health["last_ok"] and not health["error"]
            task = next(t for t in tasks if t["key"] == "PAY-1")
            assert task["status"] == expected
            assert task["revisions"] == (2 if scenario == "S07" else 1)
        else:
            assert (
                not tasks
                and not health["last_ok"]
                and health["error"] == "invalid_page"
            )
        assert (
            c.delete(
                org + "/connections/" + connection, headers={**h, "If-Match": "0"}
            ).status_code
            == 204
        )
        assert not c.get(p + "/tasks", headers=h).json()["items"]
    finally:
        engine.dispose()
        with admin.begin() as db:
            db.execute(text("UPDATE outbox SET sent=now() WHERE job=:id"), {"id": jid})


def test_extraction(workspace, admin, databases, monkeypatch, tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from uuid import UUID

    from app.ai.providers import Recorded, Result
    from app.core.db import build_engine
    from app.workers.tasks import claim, finish

    monkeypatch.setenv("ARTIFACT_ROOT", str(tmp_path))
    monkeypatch.setenv("CI", "true")
    monkeypatch.setenv("EXTRACTION_INPUT_NANOUSD", "1")
    monkeypatch.setenv("EXTRACTION_OUTPUT_NANOUSD", "2")
    c, identity = workspace
    _, h = identity()
    user, b = identity()
    org = create(c, h)
    p = create(c, h, org + "/projects")
    other = create(c, h, org + "/projects")
    change(c, h, org, user, "member")
    change(c, h, p, user, "member")

    def post(path, data, headers=h):
        return c.post(
            path, json=data, headers={**headers, "Idempotency-Key": str(uuid4())}
        )

    connection = post(
        org + "/connections", {"provider": "jira", "scenario": "S04"}
    ).json()["id"]
    source = post(p + "/sources", {"connection": connection, "selector": "PAY"}).json()[
        "id"
    ]
    engine = build_engine(databases[3])

    def run(job):
        ticket = claim(engine, UUID(job))
        assert ticket
        return finish(engine, ticket)

    sync = post(p + "/syncs", {"source": source, "mode": "full"}).json()["id"]
    for _ in range(3):
        assert run(sync)
    tasks = c.get(p + "/tasks", headers=h).json()["items"]
    path = p + "/extractions"
    body = {"revision": tasks[0]["revision"]}
    assert post(path, body, b).status_code == 403
    assert post(other + "/extractions", body).status_code == 404
    assert c.get(p + "/review", headers=b).status_code == 403

    def review():
        return c.get(p + "/review", headers=h).json()["items"]

    live = post(path, {**body, "lane": "gpt"}).json()["id"]
    assert not run(live)
    assert review()[0]["error"] == "budget_exhausted"
    with admin.begin() as db:
        db.execute(
            text("""INSERT INTO budgets(org,project,period,lane,cap)
        SELECT org,project,date_trunc('month',now())::date,'mock',0 FROM scopes WHERE id=:s"""),
            {"s": source},
        )
    job = post(path, body).json()["id"]
    assert not run(job)
    assert review()[0]["state"] == "paused"
    with admin.begin() as db:
        db.execute(
            text(
                "UPDATE budgets SET cap=3800 WHERE project=(SELECT project FROM scopes WHERE id=:s) AND lane='mock'"
            ),
            {"s": source},
        )
    assert (
        post(
            p + "/jobs/" + job + "/resume", {"reason": "Synthetic cap approved"}
        ).status_code
        == 202
    )
    ticket = claim(engine, UUID(job))
    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(lambda t: finish(engine, t), [ticket, ticket])) == [
            False,
            True,
        ]
    assert post(path, body).json()["id"] == job
    assert (
        review()[0]["proposals"][0]["evidence"][0]["quote"] == tasks[0]["description"]
    )
    with admin.begin() as db:
        assert (
            db.scalar(
                text(
                    "UPDATE budgets SET cap=8000 WHERE project=(SELECT project FROM scopes WHERE id=:s) AND lane='mock' AND reserved=0 RETURNING spent"
                ),
                {"s": source},
            )
            == 160
        )
    bad = post(path, {"revision": tasks[1]["revision"]}).json()["id"]
    original = Recorded.structured

    def invalid(self, segment):
        result = original(self, segment)
        item = result.body["items"][0]
        return Result(
            {"items": [item, {**item, "subject": "invented"}]},
            64,
            96,
            "stop",
            "fixture",
        )

    monkeypatch.setattr(Recorded, "structured", invalid)
    assert not run(bad)
    assert review()[0]["error"] == "unknown_subject" and review()[0]["proposals"] == []
    assert (
        c.delete(
            org + "/connections/" + connection, headers={**h, "If-Match": "0"}
        ).status_code
        == 204
    )
    assert not review()
    monkeypatch.setattr(Recorded, "structured", original)
    meet = post(org + "/connections", {"provider": "meet", "scenario": "S06"}).json()[
        "id"
    ]
    selection = post(
        p + "/sources", {"connection": meet, "selector": "conferenceRecords/M"}
    ).json()["id"]
    sync = post(p + "/syncs", {"source": selection, "mode": "full"}).json()["id"]
    assert run(sync) and run(sync)
    inputs = c.get(p + "/review", headers=h).json()["inputs"]
    first, second = sorted(inputs, key=lambda s: s["key"])
    meeting = post(path, {"revision": first["revision"]}).json()["id"]
    assert run(meeting)
    assert [item["kind"] for item in review()[0]["proposals"]] == ["risk", "rationale"]
    calls = []

    def uncertain(self, segment):
        calls.append(segment.revision)
        raise TimeoutError

    monkeypatch.setattr(Recorded, "structured", uncertain)
    pending = post(path, {"revision": second["revision"]}).json()["id"]
    assert not run(pending)
    assert review()[0]["held"] and review()[0]["error"] == "meter_unknown"
    dashboard = c.get(p + "/jobs/operations", headers=h).json()
    counters = dashboard["metrics"]
    assert counters["held_executions"] == 1 and counters["paused"] >= 1
    with admin.connect() as db:
        held = db.scalar(
            text("SELECT held FROM executions WHERE job=:j"), {"j": pending}
        )
        assert counters["mock_reserved"] == held == 3800
    assert counters["metered_executions"] >= 1 and counters["input_tokens"] > 0
    assert "check_meter" in dashboard["alerts"]
    assert (
        post(p + "/jobs/" + pending + "/resume", {"reason": "Retry"}).status_code == 409
    )
    assert not claim(engine, UUID(pending))
    assert calls == [second["revision"]]
    with admin.begin() as db:
        db.execute(
            text(
                "UPDATE outbox SET sent=now() WHERE job IN (SELECT id FROM jobs WHERE source=:s)"
            ),
            {"s": selection},
        )
    engine.dispose()
    with admin.begin() as db:
        db.execute(
            text(
                "UPDATE outbox SET sent=now() WHERE job IN (SELECT id FROM jobs WHERE source=:s)"
            ),
            {"s": source},
        )


@pytest.mark.parametrize("scenario", ["S09", "S34"])
def test_knowledge(workspace, admin, databases, monkeypatch, tmp_path, scenario):
    from concurrent.futures import ThreadPoolExecutor
    from uuid import UUID

    from app.core.db import build_engine
    from app.workers.tasks import claim, finish

    monkeypatch.setenv("ARTIFACT_ROOT", str(tmp_path))
    c, identity = workspace
    owner, h = identity()
    user, b = identity()
    org = create(c, h)
    p = create(c, h, org + "/projects")
    other = create(c, h, org + "/projects")
    assert c.get(p + "/timeline", headers=b).status_code == 404
    change(c, h, org, user, "member")
    change(c, h, p, user, "member")

    def post(path, data, headers=h, key=None):
        return c.post(
            path, json=data, headers={**headers, "Idempotency-Key": key or str(uuid4())}
        )

    engine = build_engine(databases[3])
    for provider, selector in (
        [("jira", "PAY"), ("slack", "C1")] if scenario == "S09" else [("jira", "PAY")]
    ):
        cid = post(
            org + "/connections", {"provider": provider, "scenario": scenario}
        ).json()["id"]
        sid = post(p + "/sources", {"connection": cid, "selector": selector}).json()[
            "id"
        ]
        jid = UUID(post(p + "/syncs", {"source": sid, "mode": "full"}).json()["id"])
        for _ in range(2 if scenario == "S34" else 1):
            assert finish(engine, claim(engine, jid))
        with admin.begin() as db:
            db.execute(text("UPDATE outbox SET sent=now() WHERE job=:id"), {"id": jid})
    engine.dispose()

    def timeline():
        return c.get(p + "/timeline", headers=h).json()["items"][0]

    item = timeline()
    assert item["current"]["owner"]["label"] == "unverified"
    assert item["current"]["status"]["label"] == "conflicting"
    assert item["current"]["status"]["value"] == (
        "Blocked" if scenario == "S09" else None
    )
    assert c.get(p + "/reviews", headers=b).status_code == 403
    reviews = c.get(p + "/reviews", headers=h).json()["items"]
    assert len(reviews) == 1
    selected = reviews[0]
    assert selected["left_id"] < selected["right_id"]
    path = p + "/reviews/" + selected["id"] + "/resolve"
    body = {"version": 0, "replacement": "In progress", "reason": "Confirmed in review"}
    assert post(path, body, b).status_code == 403
    assert post(path, {**body, "version": 1}).status_code == 409
    assert post(path, {**body, "reason": " "}).status_code == 422
    with ThreadPoolExecutor(2) as pool:
        results = list(
            pool.map(
                lambda key: post(path, body, key=key), [str(uuid4()), str(uuid4())]
            )
        )
    assert sorted(r.status_code for r in results) == [200, 409]
    corrected = timeline()
    assert corrected["current"]["status"]["value"] == "In progress"
    evidence = corrected["evidence"]
    assert len(evidence) == len(item["evidence"]) + 1
    assert any(e["author"] == owner and e["reason"] == body["reason"] for e in evidence)
    original = next(e for e in evidence if e["field"] == "owner")
    assert (
        c.get(other + "/evidence/" + original["evidence"], headers=h).status_code == 404
    )
    assert (
        c.get(p + "/evidence/" + original["evidence"], headers=h).json()["revision"]
        == original["revision"]
    )
    request = post(
        p + "/reviews", {"assertion": original["id"], "reason": "Check assignment"}, b
    ).json()["id"]
    assert (
        post(
            p + "/reviews/" + request + "/resolve", {**body, "replacement": "Sam"}
        ).status_code
        == 422
    )
    assert (
        c.delete(
            org + "/connections/" + cid, headers={**h, "If-Match": "0"}
        ).status_code
        == 204
    )
    if scenario == "S09":
        restored = timeline()
        assert restored["current"]["status"]["value"] == "Blocked"
        assert not any(e["origin"] == "human" for e in restored["evidence"])
    assert not any(
        i["conflict"] for i in c.get(p + "/reviews", headers=h).json()["items"]
    )


def test_knowledge_thread_links(workspace, admin, databases, monkeypatch, tmp_path):
    from uuid import UUID

    from app.core.db import build_engine
    from app.workers.tasks import claim, finish

    monkeypatch.setenv("ARTIFACT_ROOT", str(tmp_path))
    c, identity = workspace
    _, h = identity()
    org = create(c, h)
    p = create(c, h, org + "/projects")

    def post(path, data):
        return c.post(
            path, json=data, headers={**h, "Idempotency-Key": str(uuid4())}
        ).json()["id"]

    engine = build_engine(databases[3])
    for provider, selector, scenario, pages in [
        ("jira", "PAY", "S13", 2),
        ("slack", "C1", "S08", 2),
        ("meet", "conferenceRecords/M", "S08", 1),
    ]:
        connection = post(
            org + "/connections", {"provider": provider, "scenario": scenario}
        )
        source = post(p + "/sources", {"connection": connection, "selector": selector})
        jid = UUID(post(p + "/syncs", {"source": source, "mode": "full"}))
        for _ in range(pages):
            assert finish(engine, claim(engine, jid))
        with admin.begin() as db:
            db.execute(text("UPDATE outbox SET sent=now() WHERE job=:id"), {"id": jid})
    thread = post(p + "/conversations", {"title": "Evidence"})
    messages = p + "/conversations/" + thread + "/messages"
    for question in (
        "Why is PAY-1 blocked?",
        "When?",
        "Is PAY-1 resolved?",
        "PAY-1 or PAY-2?",
        "gateway keys",
    ):
        job = UUID(post(messages, {"question": question}))
        assert finish(engine, claim(engine, job))
        with admin.begin() as db:
            db.execute(text("UPDATE outbox SET sent=now() WHERE job=:id"), {"id": job})
    turns = c.get(messages, headers=h).json()["items"]
    assert any(
        "gateway keys" in claim["text"] for claim in turns[0]["answer"]["claims"]
    )
    assert turns[1]["answer"]["claims"][0]["text"].startswith("Recorded on")
    assert turns[2]["answer"]["claims"][0]["label"] == "conflicting"
    assert len(turns[2]["citations"]) == 2 and turns[2]["answer"]["gaps"]
    assert not turns[3]["answer"]["claims"]
    assert turns[4]["answer"]["claims"]
    for turn in turns:
        allowed = {ref["id"] for ref in turn["citations"]}
        assert all(
            set(claim["citation_ids"]) <= allowed for claim in turn["answer"]["claims"]
        )
    engine.dispose()
    data = c.get(p + "/timeline", headers=h).json()
    assert data["refreshed"] and len(data["sources"]) == 3
    issue = next(t for t in data["items"] if t["key"] == "PAY-1")
    assert issue["current"]["blocker"]["label"] == "potentially unresolved"
    assert issue["current"]["depends_on"]["value"] == "PAY-2"
    quotes = [e["excerpt"] for e in issue["evidence"] if e["field"] == "discussion"]
    assert (
        len(quotes) == 3
        and any("See meeting M" in q for q in quotes)
        and any("at risk" in q for q in quotes)
    )


def test_assistant(workspace, admin, databases, monkeypatch, tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from uuid import UUID

    from app.core.db import build_engine
    from app.workers.tasks import claim, finish

    monkeypatch.setenv("ARTIFACT_ROOT", str(tmp_path))
    c, identity = workspace
    _, h = identity()
    user, b = identity()
    org = create(c, h)
    p = create(c, h, org + "/projects")
    sibling = create(c, h, org + "/projects")
    change(c, h, org, user, "member")
    change(c, h, p, user, "member")

    def post(url, data, headers=h, key=None):
        return c.post(
            url, json=data, headers={**headers, "Idempotency-Key": key or str(uuid4())}
        )

    engine = build_engine(databases[3])

    from time import perf_counter

    durations = []

    def process(jid):
        ticket = claim(engine, UUID(jid))
        start = perf_counter()
        assert ticket and finish(engine, ticket)
        durations.append(round(1000 * (perf_counter() - start), 2))
        assert not finish(engine, ticket)
        with admin.begin() as db:
            db.execute(text("UPDATE outbox SET sent=now() WHERE job=:id"), {"id": jid})

    connection = post(
        org + "/connections", {"provider": "jira", "scenario": "S04"}
    ).json()["id"]
    source = post(p + "/sources", {"connection": connection, "selector": "PAY"}).json()[
        "id"
    ]
    sync = post(p + "/syncs", {"source": source, "mode": "full"}).json()["id"]
    for _ in range(3):
        process(sync)
    route = p + "/conversations"
    key = str(uuid4())
    thread = post(route, {"title": "Private"}, b, key).json()["id"]
    assert post(route, {"title": "Private"}, b, key).json()["id"] == thread
    path = route + "/" + thread + "/messages"
    assert c.get(path, headers=h).status_code == 404
    assert post(path, {"question": "Read"}, h).status_code == 404
    assert c.get(path.replace(p, sibling), headers=h).status_code == 404
    assert c.get(route, headers=h).json()["items"] == []

    def turns():
        return c.get(path, headers=b).json()["items"]

    def ask(question, **extra):
        body = {"question": question, **extra}
        key = str(uuid4())
        job = post(path, body, b, key).json()["id"]
        assert post(path, body, b, key).json()["id"] == job
        assert post(path, {"question": "Changed"}, b, key).status_code == 409
        assert c.get(p + "/jobs/" + job, headers=h).status_code == 404
        process(job)
        return turns()[-1]

    assert ask("When?")["answer"]["gaps"]
    assert ask("What is PAY-1 status?")["answer"]["claims"][0]["text"].endswith("Done")
    assert ask("When?")["answer"]["claims"][0]["text"].startswith("Recorded on")
    turn = ask("Is PAY-1 resolved?", as_of="2026-12-01T09:02:00Z")
    assert "not confirmed in the available records" in turn["answer"]["gaps"][0]
    assert turn["citations"][0]["excerpt"] == "Blocked"
    assert ask("How many tasks are done?")["answer"]["claims"][0]["text"].endswith("1")
    with ThreadPoolExecutor(2) as pool:
        results = list(
            pool.map(
                lambda key: post(path, {"question": "PAY-2 status"}, b, key),
                [str(uuid4()), str(uuid4())],
            )
        )
    assert sorted(r.status_code for r in results) == [202, 409]
    process(next(r.json()["id"] for r in results if r.status_code == 202))
    assert [t["seq"] for t in turns()] == [1, 3, 5, 7, 9, 11]
    assert not any(t["investigation"] for t in turns())
    question = "What is the status of PAY-1's dependency?"
    linked = ask(question)
    print("cold investigation ms", durations[-1])
    assert linked["investigation"] == {"steps": 2, "calls": 2}
    assert [claim["text"] for claim in linked["answer"]["claims"]] == [
        "PAY-1 · depends on · PAY-2",
        "PAY-2 · status · In Progress",
    ]
    from app.investigation.tools import ReadTools

    for _ in range(3):
        with monkeypatch.context() as patch:
            patch.setattr("app.investigation.graph.route", lambda q: None)
            fixed = ask(question)
        traced = ask(question)
        assert len(fixed["answer"]["claims"]) < 2
        assert traced["answer"]["claims"] == linked["answer"]["claims"]
        assert len(traced["citations"]) == 2
        print("paired worker ms", durations[-2:])
    original = ReadTools.invoke
    attempts = []

    def transient(self, request):
        attempts.append(request)
        if len(attempts) == 1:
            raise TimeoutError
        return original(self, request)

    with monkeypatch.context() as patch:
        patch.setattr(ReadTools, "invoke", transient)
        assert ask(question)["investigation"] == {"steps": 2, "calls": 3}
    jid = post(path, {"question": question}, b).json()["id"]
    ticket = claim(engine, UUID(jid))
    with admin.begin() as db:
        db.execute(
            text("UPDATE checkpoints SET deadline=started WHERE job=:id"), {"id": jid}
        )
        db.execute(text("UPDATE outbox SET sent=now() WHERE job=:id"), {"id": jid})
    assert finish(engine, ticket)
    assert turns()[-1]["investigation"] == {"steps": 0, "calls": 0}
    assert not turns()[-1]["answer"]["claims"]
    from itertools import pairwise
    from types import SimpleNamespace

    from app.assistant.answer import Claim
    from app.investigation.tools import Result

    nodes = [uuid4() for _ in range(6)]
    edges = [
        SimpleNamespace(entity=a, target=b, id=uuid4(), field="depends_on")
        for a, b in pairwise(nodes)
    ]
    visits = []

    def follow(request):
        visits.append(request.entity)
        edge = edges[nodes.index(request.entity)]
        return Result(
            claims=(
                Claim(
                    text="edge",
                    label="confirmed",
                    citation_ids=[str(edge.id)],
                    as_of="synthetic",
                ),
            ),
            next_id=edge.target,
        )

    fake = SimpleNamespace(
        rows=edges,
        root=lambda _: nodes[0],
        sources={str(e.id): e for e in edges},
        invoke=follow,
    )
    with monkeypatch.context() as patch:
        patch.setattr("app.investigation.graph.scope", lambda *_: fake)
        capped = ask("Trace PAY-1 dependency chain")
        assert capped["investigation"] == {"steps": 4, "calls": 4}
        assert visits == nodes[:4] and not capped["answer"]["claims"]
        edges[1].target = nodes[0]
        visits.clear()
        repeated = ask("Trace PAY-1 dependency chain")
        assert visits == nodes[:2] and not repeated["answer"]["claims"]
    interrupted = post(path, {"question": question}, b).json()["id"]
    resume = claim(engine, UUID(interrupted))

    def interrupt(*_):
        raise RuntimeError("simulated interruption")

    with monkeypatch.context() as patch:
        patch.setattr("app.investigation.graph.complete", interrupt)
        with pytest.raises(RuntimeError, match="simulated interruption"):
            finish(engine, resume)

    def counters():
        with admin.begin() as db:
            return db.execute(
                text(
                    "SELECT deadline,step,calls,tokens FROM checkpoints WHERE job=:id"
                ),
                {"id": interrupted},
            ).one()

    before = counters()
    assert before.step == before.calls == 2
    assert finish(engine, resume)
    assert counters() == before
    assert turns()[-1]["answer"] == linked["answer"]
    with admin.begin() as db:
        db.execute(
            text("UPDATE outbox SET sent=now() WHERE job=:id"), {"id": interrupted}
        )
    pending = claim(engine, UUID(post(path, {"question": question}, b).json()["id"]))
    assert (
        c.delete(
            org + "/connections/" + connection, headers={**h, "If-Match": "0"}
        ).status_code
        == 204
    )
    assert not finish(engine, pending)
    assert all(not turn["citations"] for turn in turns())
    assert ask("When?")["answer"]["gaps"]
    engine.dispose()


def test_handover(workspace, admin, databases, monkeypatch, tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from uuid import UUID

    from app.core.db import build_engine
    from app.workers.tasks import claim, finish

    monkeypatch.setenv("ARTIFACT_ROOT", str(tmp_path))
    c, identity = workspace
    actor, h = identity()
    user, b = identity()
    org = create(c, h)
    p = create(c, h, org + "/projects")
    other = create(c, h, org + "/projects")
    change(c, h, org, user, "member")
    change(c, h, p, user, "member")
    engine = build_engine(databases[3])

    def post(url, data, headers=h, key=None):
        return c.post(
            url, json=data, headers={**headers, "Idempotency-Key": key or str(uuid4())}
        )

    def process(job):
        ticket = claim(engine, UUID(job))
        if c.get(p + "/jobs/" + job, headers=h).json()["kind"] == "draft":
            from app.handover import service

            save = service.save

            def crash(*args):
                save(*args)
                raise RuntimeError("interrupted before commit")

            with monkeypatch.context() as patch:
                patch.setattr(service, "save", crash)
                with pytest.raises(RuntimeError, match="interrupted before commit"):
                    finish(engine, ticket)
            with admin.begin() as db:
                assert not db.scalar(
                    text(
                        "SELECT count(*) FROM snapshots s JOIN draft_requests d ON d.id=s.request WHERE d.job=:job"
                    ),
                    {"job": job},
                )
        assert ticket and finish(engine, ticket)
        assert not finish(engine, ticket)
        with admin.begin() as db:
            db.execute(text("UPDATE outbox SET sent=now() WHERE job=:j"), {"j": job})

    people = {
        r["user_id"]: r["id"]
        for r in c.get(p + "/handovers", headers=h).json()["people"]
    }
    transfers = p + "/transitions"
    data = {"outgoing": people[actor], "type": "temporary", "starts": "2027-01-01"}
    assert post(transfers, data).status_code == 422
    assert post(transfers, {**data, "ends": "2026-01-01"}).status_code == 422

    def generate(payload):
        key = str(uuid4())
        result = post(transfers, payload, key=key)
        assert result.status_code == 201, result.text
        assert post(transfers, payload, key=key).json() == result.json()
        tid = result.json()["id"]
        base = transfers + "/" + tid
        preview = c.get(base + "/preview", headers=h).json()
        assert c.get(base.replace(p, other) + "/preview", headers=h).status_code == 404
        key = str(uuid4())
        job = post(base + "/draft", {"digest": preview["digest"]}, key=key)
        assert job.status_code == 202, job.text
        assert (
            post(base + "/draft", {"digest": preview["digest"]}, key=key).json()["id"]
            == job.json()["id"]
        )
        process(job.json()["id"])
        return p + "/handovers/" + tid

    first = generate({**data, "ends": "2027-01-11"})
    assert (
        post(first + "/publish", {"seq": 1, "recipient": people[user]}).status_code
        == 409
    )
    assert c.get(first + "?seq=1", headers=b).status_code == 404
    connection = post(
        org + "/connections", {"provider": "jira", "scenario": "S04"}
    ).json()["id"]
    source = post(p + "/sources", {"connection": connection, "selector": "PAY"}).json()[
        "id"
    ]
    sync = post(p + "/syncs", {"source": source, "mode": "full"}).json()["id"]
    for _ in range(3):
        process(sync)
    with admin.begin() as db:
        db.execute(
            text("""INSERT INTO mappings(org,project,source,identity,member,verified_by)
        SELECT i.org,i.project,i.source,i.id,:member,:actor FROM identities i WHERE i.source=:s AND i.external='a1'"""),
            {"member": people[actor], "actor": actor, "s": source},
        )
    sync = post(p + "/syncs", {"source": source, "mode": "full"}).json()["id"]
    for _ in range(3):
        process(sync)
    path = generate({**data, "type": "permanent", "incoming": people[user]})
    dashboard = c.get(p + "/overview", headers=b).json()
    assert (
        "tasks.read" in dashboard["capabilities"]
        and "jobs.operate" not in dashboard["capabilities"]
    )
    assert dashboard["dashboard"]["counts"] == {
        "Completed": 1,
        "In progress": 1,
        "Pending": 0,
        "Blocked": 0,
        "Uncertain": 0,
    }
    assert dashboard["dashboard"]["team"] == 2
    assert dashboard["dashboard"]["sources"][0]["state"] == "Current"
    assert not c.get(other + "/overview", headers=h).json()["dashboard"]["activity"]
    snapshot = c.get(path + "?seq=1", headers=h).json()
    assert "PAY-1" in snapshot["sections"]["Responsibilities"][0]["text"], snapshot
    assert "PAY-2" in str(snapshot["sections"]["Dependencies"])
    assert (
        post(path + "/approve", {"seq": 1, "decision": "confirmed"}, b).status_code
        == 404
    )
    assert (
        post(path + "/approve", {"seq": 1, "decision": "mark_unknown"}).status_code
        == 200
    )
    assert (
        post(path + "/publish", {"seq": 1, "recipient": people[actor]}).status_code
        == 409
    )
    edit = {
        "seq": 1,
        "section": "Active",
        "changes": "<script>alert(1)</script>",
        "reason": "Confirm",
        "flag": True,
    }
    with ThreadPoolExecutor(2) as pool:
        assert sorted(
            pool.map(lambda _: post(path + "/edits", edit).status_code, range(2))
        ) == [200, 409]
    publish = {"seq": 2, "recipient": people[user]}
    assert post(path + "/publish", publish).status_code == 409
    assert (
        post(path + "/approve", {"seq": 2, "decision": "confirmed"}).status_code == 409
    )
    assert (
        post(path + "/approve", {"seq": 2, "decision": "mark_unknown"}).status_code
        == 200
    )
    from app.handover import service as transfers_service

    original_visible = transfers_service.visible
    with monkeypatch.context() as patch:
        patch.setattr(
            transfers_service,
            "visible",
            lambda w: [] if str(w.actor) == user else original_visible(w),
        )
        assert post(path + "/publish", publish).status_code == 409
    assert post(path + "/publish", publish).status_code == 200
    assert post(path + "/ack", {"seq": 2}, b).status_code == 204
    url = path + "/export?seq=2"
    report = c.get(url, headers=b)
    assert (
        report.status_code == 200
        and "&lt;script&gt;" in report.text
        and "<script>" not in report.text
    )
    assert c.get(path + "?seq=1", headers=b).status_code == 409
    with admin.begin() as db:
        db.execute(
            text("UPDATE scopes SET last_ok=clock_timestamp() WHERE id=:s"),
            {"s": source},
        )
    stale = c.get(url, headers=b)
    assert stale.status_code == 409 and stale.content == b""
    temporary = generate({**data, "incoming": people[user], "ends": "2027-01-09"})
    assert (
        post(temporary + "/approve", {"seq": 1, "decision": "mark_unknown"}).status_code
        == 200
    )
    with admin.begin() as db:
        db.execute(
            text("UPDATE scopes SET last_ok=clock_timestamp() WHERE id=:s"),
            {"s": source},
        )
    release = {"seq": 1, "recipient": people[user]}
    assert post(temporary + "/publish", release).status_code == 409
    assert any(
        t["id"] == temporary.split("/")[-1] and t["state"] == "stale"
        for t in c.get(p + "/handovers", headers=h).json()["items"]
    )
    control = generate({**data, "incoming": people[user], "ends": "2027-01-11"})
    assert (
        post(control + "/approve", {"seq": 1, "decision": "mark_unknown"}).status_code
        == 200
    )
    assert post(control + "/publish", release).status_code == 200
    url = control + "/export?seq=1"
    assert c.get(url, headers=b).status_code == 200
    assert change(c, h, p, user, "member", False, 1).status_code == 200
    denied = c.get(url, headers=b)
    assert (
        denied.status_code == 404
        and denied.content == b""
        and "content-disposition" not in denied.headers
    )
    engine.dispose()


def test_release_permissions(workspace, databases, admin):
    from uuid import UUID

    from fastapi import HTTPException

    from app.access.service import Workspace
    from app.core.db import build_engine

    c, identity = workspace
    principal, h = identity()
    user, b = identity()
    org = create(c, h)
    p = create(c, h, org + "/projects")
    sibling = create(c, h, org + "/projects")
    assert change(c, h, org, user, "member").status_code == 200
    oid, pid = UUID(org.split("/")[-1]), UUID(p.split("/")[-1])
    pool = build_engine(databases[3], pool_size=1)
    # Expectations fixed independently from database permission rows.
    read = {"project.read"}
    member = read | {"tasks.read", "jobs.submit"}
    owner = member | {
        "members.manage",
        "audit.read",
        "grants.manage",
        "jobs.operate",
        "sources.select",
    }
    org_actions = {
        "admin": {
            "members.manage",
            "project.create",
            "audit.read",
            "connections.manage",
        },
        "member": {"project.list"},
    }
    project_actions = {
        "owner": owner,
        "member": member,
        "reviewer": read,
        "incoming": read,
    }

    def matrix(actor, project, grants, all_actions):
        for action in sorted(all_actions):
            with pool.begin() as db:
                w = Workspace(db, UUID(actor), str(uuid4()))
                if action in grants:
                    w.authorize(oid, project, action)
                else:
                    with pytest.raises(HTTPException) as exc:
                        w.authorize(oid, project, action)
                    assert exc.value.status_code == 403

    with admin.begin() as db:
        actual = set(
            db.execute(text("SELECT level,role,action FROM role_permissions")).tuples()
        )
    assert actual == {
        (level, role, a)
        for level, table in [("org", org_actions), ("project", project_actions)]
        for role, actions in table.items()
        for a in actions
    }
    for role, actor, headers in [("admin", principal, h), ("member", user, b)]:
        matrix(actor, None, org_actions[role], set.union(*org_actions.values()))
        for path in ["/members", "/audit", "/connections"]:
            assert c.get(org + path, headers=headers).status_code == (
                200 if role == "admin" else 403
            )
        assert c.get(org + "/projects", headers=headers).status_code == 200
        assert c.post(
            org + "/projects",
            headers={**headers, "Idempotency-Key": str(uuid4())},
            json={"name": "Permission control"},
        ).status_code == (201 if role == "admin" else 403)
    for version, (role, actions) in enumerate(project_actions.items()):
        actor, headers = (principal, h) if role == "owner" else (user, b)
        if role != "owner":
            assert change(c, h, p, user, role, True, version - 1).status_code == 200
            assert c.get(sibling + "/overview", headers=headers).status_code == 404
        matrix(actor, pid, actions, owner)
        overview = c.get(p + "/overview", headers=headers).json()
        assert set(overview["capabilities"]) == actions
        assert (overview["dashboard"] is not None) == ("tasks.read" in actions)
        for path, permission in [
            ("/members", "members.manage"),
            ("/audit", "audit.read"),
            ("/catalog", "sources.select"),
            ("/reviews", "jobs.operate"),
            ("/timeline", "tasks.read"),
            ("/handovers", "tasks.read"),
            ("/jobs", "project.read"),
        ]:
            response = c.get(p + path, headers=headers)
            assert response.status_code == (200 if permission in actions else 403)
            if permission not in actions:
                assert "items" not in response.json()
        result = c.post(
            p + "/jobs/probe",
            headers={**headers, "Idempotency-Key": str(uuid4())},
            json={},
        )
        assert result.status_code == (202 if "jobs.submit" in actions else 403)
        if result.status_code == 202:
            assert (
                c.post(
                    p + "/jobs/" + result.json()["id"] + "/cancel", headers=headers
                ).status_code
                == 200
            )
        if role != "owner":
            assert (
                c.put(
                    p + "/grants/" + user,
                    headers={**headers, "If-Match": str(version)},
                    json={"expires": None},
                ).status_code
                == 403
            )
    assert change(c, h, p, user, "incoming", False, 3).status_code == 200
    assert c.get(p + "/overview", headers=b).status_code == 404
    assert c.get(p + "/overview", headers=h).status_code == 200
    pool.dispose()


def test_operations(workspace, admin, databases):
    from uuid import UUID

    from app.core.db import build_engine
    from app.core.telemetry import current_parent, stage
    from app.workers.dispatch import dispatch
    from app.workers.tasks import claim, finish

    c, identity = workspace
    _, owner = identity()
    user, b = identity()
    org = create(c, owner)
    project = create(c, owner, org + "/projects")
    sibling = create(c, owner, org + "/projects")
    change(c, owner, org, user, "member")
    change(c, owner, project, user, "member")
    path = project + "/jobs"
    submitted = c.post(
        path + "/probe", headers={**owner, "Idempotency-Key": str(uuid4())}, json={}
    )
    assert submitted.status_code == 202, submitted.text
    jid = submitted.json()["id"]
    route = path + "/" + jid + "/trace"
    for url in [route, path + "/operations", path + "/metrics"]:
        assert c.get(url, headers=b).status_code == 403
        assert c.get(url).status_code == 401
    assert c.get(route.replace(project, sibling), headers=owner).status_code == 404
    with admin.begin() as db:
        db.execute(
            text("UPDATE outbox SET due=now()-interval '301 seconds' WHERE job=:job"),
            {"job": jid},
        )

    def dashboard():
        return c.get(path + "/operations", headers=owner).json()

    assert "backlog" in dashboard()["alerts"]
    with admin.begin() as db:
        db.execute(
            text(
                "UPDATE jobs SET created_at=now()-interval '301 seconds' WHERE id=:id"
            ),
            {"id": jid},
        )
    assert "queue_delay" in dashboard()["alerts"]
    body = c.get(path + "/metrics", headers=owner).text
    assert "memora_oldest_due_seconds" in body and jid not in body and "{" not in body
    assert not c.get(sibling + "/jobs/operations", headers=owner).json()["alerts"]
    worker = build_engine(databases[3])
    broker = build_engine(databases[4])

    def receive(job):
        assert job == UUID(jid)
        with stage("worker", current_parent()):
            ticket = claim(worker, job)
            assert ticket and finish(worker, ticket)

    assert dispatch(broker, receive, batch=1) == 1
    broker.dispose()
    worker.dispose()
    assert not dashboard()["alerts"]
    trace = c.get(route, headers=owner).json()
    assert trace["trace"] == submitted.headers["X-Request-ID"]
    assert trace["state"] == "succeeded"
    for item in [trace["outbox"][0], trace["attempts"][0]]:
        assert item["traceparent"][3:35] == UUID(trace["trace"]).hex
