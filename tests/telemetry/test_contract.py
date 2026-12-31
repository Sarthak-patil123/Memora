import logging
from unittest.mock import Mock

from app.extraction import service


def test_timeout_redacted(caplog, monkeypatch):
    client = Mock()
    client.structured.side_effect = TimeoutError("private-fixture-text")
    monkeypatch.setattr(service, "Recorded", lambda: client)
    with caplog.at_level(logging.WARNING):
        assert service.infer(Mock(lane="mock", segment="private-fixture-text")) is None
    assert "provider_timeout" in caplog.text
    assert "private-fixture-text" not in caplog.text


def test_only_bounded_stage_names():
    import pytest
    from prometheus_client import generate_latest

    from app.core.telemetry import PARENT, REGISTRY, current_parent, stage

    with stage("http"):
        assert PARENT.fullmatch(current_parent())
        with (
            pytest.raises(ValueError, match="unknown telemetry"),
            stage("user-private-fixture"),
        ):
            pytest.fail()
    data = generate_latest(REGISTRY)
    assert b"user-private-fixture" not in data and b'stage="http"' in data


def test_scrape_requires_configuration(monkeypatch):
    from secrets import token_hex

    from fastapi.testclient import TestClient

    from app.main import create_app

    monkeypatch.setenv("DATABASE_URL", "postgresql://localhost/test")
    monkeypatch.delenv("MEMORA_METRICS_TOKEN", raising=False)
    with TestClient(create_app()) as c:
        path = "/internal/metrics"
        assert c.get(path).status_code == 404
        secret = token_hex(32)
        monkeypatch.setenv("MEMORA_METRICS_TOKEN", secret)
        assert c.get(path, headers={"Authorization": "Bearer wrong"}).status_code == 404
        result = c.get(path, headers={"Authorization": "Bearer " + secret})
        assert result.status_code == 200 and "memora_stage_seconds" in result.text
        assert secret not in result.text and "trace=" not in result.text
