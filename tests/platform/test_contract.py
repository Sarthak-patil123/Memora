import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.main import create_app


def test_missing_config(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(ValidationError):
        create_app()


def test_pool_lifecycle(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://localhost/test")
    app = create_app()
    with TestClient(app):
        pool = app.state.engine.pool
        assert pool.size() == 4
    assert app.state.engine.pool is not pool


def test_recovery(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://localhost/test")
    states = iter([False, True])

    async def probe(url):
        return next(states)

    client = TestClient(create_app(probe))
    failed = client.get("/ready")
    assert failed.status_code == 503
    assert failed.json() == {"status": "unavailable"}
    assert client.get("/live").status_code == 200
    assert client.get("/ready").json() == {"status": "ready"}


def test_bad_config_is_redacted(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "invalid-private-canary")
    with pytest.raises(ValidationError) as error:
        create_app()
    assert "private-canary" not in str(error.value)


def test_driver_failure_is_redacted(monkeypatch):
    import psycopg

    def unavailable(*args, **kwargs):
        raise psycopg.OperationalError("private-canary")

    monkeypatch.setenv("DATABASE_URL", "postgresql://localhost/test")
    monkeypatch.setattr(psycopg, "connect", unavailable)
    client = TestClient(create_app())
    response = client.get("/ready")
    assert response.status_code == 503
    assert "private-canary" not in response.text
    assert client.get("/live").json() == {"status": "live"}


def test_ai_and_simulation_settings_redaction(monkeypatch):
    from app.core.settings import Settings

    monkeypatch.setenv("DATABASE_URL", "postgresql://localhost/test")
    monkeypatch.setenv("MODEL_PROVIDER", "openai")
    monkeypatch.setenv("EXTERNAL_AI_ENABLED", "true")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-secret-canary-value")
    monkeypatch.setenv("OPENAI_EMBEDDING_DIMENSIONS", "384")
    settings = Settings()  # type: ignore[call-arg]
    assert settings.model_provider == "openai"
    assert settings.external_ai_enabled is True
    assert settings.openai_embedding_dimensions == 384
    assert settings.openai_api_key is not None
    assert "sk-secret-canary-value" not in repr(settings)
