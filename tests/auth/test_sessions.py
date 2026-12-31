from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import create_app

BASE = "https://localhost:5173"
API = "/api/v1/auth"
SECRET = "violet river walks beyond the moon"


@pytest.fixture
def client(databases, tmp_path, monkeypatch):
    import fakeredis

    monkeypatch.setenv("DATABASE_URL", databases[1])
    monkeypatch.setenv("AUTH_DATABASE_URL", databases[2])
    monkeypatch.setenv("REDIS_URL", "redis://localhost")
    monkeypatch.setenv("MAILBOX", str(tmp_path))
    app = create_app()
    with TestClient(app, base_url=BASE, headers={"Origin": BASE}) as c:
        app.state.auth.cache = fakeredis.FakeRedis()
        yield c


def enroll(client, tmp_path):
    data = {"email": f"{uuid4().hex}@example.org", "password": SECRET}
    url = API + "/register"
    first = client.post(url, json=data)
    assert first.status_code == 202
    assert first.content == client.post(url, json=data).content
    assert client.post(API + "/login", json=data).status_code == 401
    code = next(tmp_path.glob("verify-*")).read_text().splitlines()[-1]
    payload = {"challenge": code}
    assert client.post(API + "/verify", json=payload).status_code == 204
    assert client.post(API + "/verify", json=payload).status_code == 400
    return data


def login(client, data):
    response = client.post(API + "/login", json=data)
    assert response.status_code == 200
    assert "HttpOnly" in response.headers["set-cookie"]
    return {"Authorization": "Bearer " + response.json()["access_token"]}


def test_rotation(client, tmp_path):
    headers = login(client, enroll(client, tmp_path))
    assert client.get(API + "/sessions", headers=headers).status_code == 200
    assert client.post(API + "/refresh").status_code == 403
    csrf = client.get(API + "/csrf").json()["nonce"]
    cookie = client.cookies.get("__Host-refresh")
    barrier = Barrier(2)

    def rotate(_):
        barrier.wait(timeout=5)
        return client.post(
            API + "/refresh",
            headers={"Cookie": "__Host-refresh=" + cookie, "X-CSRF-Token": csrf},
        )

    with ThreadPoolExecutor(max_workers=2) as workers:
        results = list(workers.map(rotate, range(2)))
    assert sorted(r.status_code for r in results) == [200, 401]
    for h in (
        headers,
        {
            "Authorization": "Bearer "
            + next(r.json()["access_token"] for r in results if r.status_code == 200)
        },
    ):
        assert client.get(API + "/sessions", headers=h).status_code == 401


def test_expired_verification(client, tmp_path):
    data = {"email": "expiry@example.org", "password": SECRET}
    client.post(API + "/register", json=data)
    code = next(tmp_path.glob("verify-*")).read_text().splitlines()[-1]
    auth = client.app.state.auth
    later = auth.now() + timedelta(hours=24)
    auth.now = lambda: later
    assert client.post(API + "/verify", json={"challenge": code}).status_code == 400


def test_devices_and_sign_out(client, tmp_path):
    data = enroll(client, tmp_path)
    first = login(client, data)
    second = login(client, data)
    path = API + "/sessions"
    rows = client.get(path, headers=second).json()["items"]
    assert len(rows) == 2
    other = next(row["id"] for row in rows if not row["current"])
    assert client.delete(path + "/" + other, headers=second).status_code == 204
    assert client.get(path, headers=first).status_code == 401
    assert client.get(path, headers=second).status_code == 200
    third = login(client, data)
    assert client.post(API + "/logout-all", headers=third).status_code == 204
    for token in (second, third):
        assert client.get(path, headers=token).status_code == 401


def test_recovery(client, tmp_path):
    data = enroll(client, tmp_path)
    first = login(client, data)
    assert (
        client.post(API + "/forgot", json={"email": data["email"]}).status_code == 202
    )
    code = next(tmp_path.glob("reset-*")).read_text().splitlines()[-1]
    body = {"challenge": code, "new_password": SECRET + " again"}
    assert client.post(API + "/reset", json=body).status_code == 204
    assert client.post(API + "/reset", json=body).status_code == 400
    assert client.get(API + "/sessions", headers=first).status_code == 401
    assert client.post(API + "/login", json=data).status_code == 401
    data["password"] = body["new_password"]
    login(client, data)


def test_password_and_deactivation(client, tmp_path):
    data = enroll(client, tmp_path)
    first = login(client, data)
    body = {"current": SECRET, "new_password": SECRET + " plus"}
    assert client.put(API + "/password", headers=first, json=body).status_code == 204
    assert client.get(API + "/sessions", headers=first).status_code == 401
    data["password"] = body["new_password"]
    current = login(client, data)
    assert (
        client.request(
            "DELETE",
            API + "/account",
            headers=current,
            json={"current": data["password"]},
        ).status_code
        == 204
    )
    assert client.post(API + "/login", json=data).status_code == 401


def test_logout(client, tmp_path):
    first = login(client, enroll(client, tmp_path))
    assert (
        client.post(
            API + "/logout", headers={"Origin": "https://other.invalid"}
        ).status_code
        == 403
    )
    nonce = client.get(API + "/csrf").json()["nonce"]
    assert (
        client.post(API + "/logout", headers={"X-CSRF-Token": nonce}).status_code == 204
    )
    assert client.get(API + "/sessions", headers=first).status_code == 401
    assert "__Host-refresh" not in client.cookies


def test_outage(client, monkeypatch):
    from redis.exceptions import ConnectionError

    def offline():
        raise ConnectionError

    monkeypatch.setattr(client.app.state.auth.cache, "pipeline", offline)
    assert (
        client.post(API + "/forgot", json={"email": "demo@example.org"}).status_code
        == 503
    )


def test_limit_and_validation(client):
    body = {"email": "demo@example.org"}
    for _ in range(15):
        assert client.post(API + "/forgot", json=body).status_code == 202
    assert client.post(API + "/forgot", json=body).status_code == 429
    bad = client.post(API + "/register", json={"password": SECRET})
    assert bad.status_code == 422 and SECRET not in bad.text


def test_restart_and_key_retirement(client, tmp_path):
    import fakeredis

    first = login(client, enroll(client, tmp_path))
    old_key = client.app.state.auth.key.public_key()
    with TestClient(create_app(), base_url=BASE, headers={"Origin": BASE}) as restarted:
        auth = restarted.app.state.auth
        auth.cache = fakeredis.FakeRedis()
        fresh = auth.keys[auth.kid]
        auth.keys[auth.kid] = old_key
        assert restarted.get(API + "/sessions", headers=first).status_code == 200
        auth.keys[auth.kid] = fresh
        assert restarted.get(API + "/sessions", headers=first).status_code == 401
        restarted.cookies.update(client.cookies)
        nonce = restarted.get(API + "/csrf").json()["nonce"]
        assert (
            restarted.post(
                API + "/refresh", headers={"X-CSRF-Token": nonce}
            ).status_code
            == 200
        )


def test_idle_and_reset_expiry(client, tmp_path):
    data = enroll(client, tmp_path)
    access = login(client, data)
    client.post(API + "/forgot", json={"email": data["email"]})
    code = next(tmp_path.glob("reset-*")).read_text().splitlines()[-1]
    auth = client.app.state.auth
    later = auth.now() + timedelta(minutes=15)
    auth.now = lambda: later
    assert (
        client.post(
            API + "/reset",
            json={"challenge": code, "new_password": SECRET + " changed"},
        ).status_code
        == 400
    )
    later += timedelta(days=7)
    assert client.get(API + "/sessions", headers=access).status_code == 401
    nonce = client.get(API + "/csrf").json()["nonce"]
    assert (
        client.post(API + "/refresh", headers={"X-CSRF-Token": nonce}).status_code
        == 401
    )
