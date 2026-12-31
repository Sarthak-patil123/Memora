from fastapi.testclient import TestClient

from app.main import create_app


def test_admission(monkeypatch, tmp_path):
    async def healthy(url):
        return True

    monkeypatch.setenv("DATABASE_URL", "postgresql://localhost/test")
    marker = tmp_path / "admit"
    monkeypatch.setenv("MEMORA_ADMISSION_FILE", str(marker))
    marker.touch()
    with TestClient(create_app(healthy)) as client:
        assert client.get("/ready").json() == {"status": "ready"}
        marker.unlink()
        assert client.get("/ready").status_code == 503
        assert client.get("/live").status_code == 200
        assert client.post("/api/v1/auth/login").status_code == 503
        marker.touch()
        assert client.get("/ready").status_code == 200
