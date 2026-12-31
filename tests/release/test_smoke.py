import runpy
from pathlib import Path
from uuid import uuid4

import httpx
import pytest

probe = runpy.run_path(str(Path(__file__).parents[2] / "infra/release/smoke.py"))[
    "smoke"
]


@pytest.mark.parametrize("status", [503, 200])
def test_closed(status, monkeypatch):
    monkeypatch.delenv("SMOKE_ORG", raising=False)

    def handler(request):
        assert request.url.path == "/ready"
        return httpx.Response(status, json={"status": "ready"})

    with (
        httpx.Client(
            base_url="https://localhost", transport=httpx.MockTransport(handler)
        ) as client,
        pytest.raises(ValueError if status == 503 else KeyError),
    ):
        probe(client)


@pytest.mark.parametrize("wrong_source", [False, True])
def test_probe(tmp_path, monkeypatch, wrong_source):
    ids = {k: str(uuid4()) for k in ["ORG", "PROJECT", "SOURCE", "KEY"]}
    for k, v in ids.items():
        monkeypatch.setenv("SMOKE_" + k, v)
    password = tmp_path / "secret"
    password.write_text(str(uuid4()))
    monkeypatch.setenv("SMOKE_PASSWORD_FILE", str(password))
    monkeypatch.setenv("SMOKE_EMAIL", "fixture@example.test")
    job = str(uuid4())
    seen = []

    def handler(request):
        path = request.url.path
        seen.append(path)
        if path == "/ready":
            return httpx.Response(200, json={"status": "ready"})
        if path.endswith("/login"):
            return httpx.Response(200, json={"access_token": "fixture"})
        if "Authorization" not in request.headers:
            return httpx.Response(401)
        if path.endswith("/syncs"):
            assert request.headers["Idempotency-Key"] == ids["KEY"]
            return httpx.Response(202, json={"id": job})
        if path.endswith(job):
            return httpx.Response(200, json={"id": job, "state": "succeeded"})
        if path.endswith("/tasks"):
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "source": str(uuid4()) if wrong_source else ids["SOURCE"],
                            "title": "Verify payment integration",
                        }
                    ]
                },
            )
        if path.endswith("/csrf"):
            return httpx.Response(200, json={"nonce": "nonce"})
        assert request.headers["X-CSRF-Token"] == "nonce"
        return httpx.Response(204)

    with httpx.Client(
        base_url="https://localhost", transport=httpx.MockTransport(handler)
    ) as client:
        if wrong_source:
            with pytest.raises(ValueError):
                probe(client)
        else:
            probe(client)
    assert seen[-1] == "/api/v1/auth/logout"
