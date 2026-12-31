import pytest

from app.search.encoder import MANIFEST, checked, split


def test_retired_vector():
    with pytest.raises(ValueError, match="retired"):
        checked([1.0] * 384, "retired")
    with pytest.raises(ValueError):
        checked([1.0] * 383, MANIFEST)


def test_offsets():
    text = "🧭 " + "gateway " * 650
    parts = list(split(text))
    assert len(parts) == 3
    assert parts[0][0] == 0 and parts[-1][1] == len(text)
    assert len(text[parts[1][0] : parts[0][1]].split()) == 40


def test_rrf_overlap():
    from datetime import UTC, datetime
    from uuid import UUID

    from app.search.service import fuse

    def row(i, lane, start, stop):
        return {
            "id": UUID(int=i),
            "lane": lane,
            "revision": UUID(int=10),
            "start_pos": start,
            "stop_pos": stop,
            "event_at": datetime(2024, 1, 1, tzinfo=UTC),
        }

    first = row(1, "lexical", 0, 10)
    second = row(2, "lexical", 9, 12)
    third = row(3, "lexical", 12, 15)
    hits = fuse([first, second, third, {**second, "lane": "vector"}], 5)
    assert [r["id"].int for r in hits] == [2, 3]
    assert hits[0]["score"] == 1 / 62 + 1 / 61


def test_populate_issue_without_text():
    from types import SimpleNamespace as Row
    from uuid import uuid4

    from app.search.index import populate

    writes = []
    w = Row(
        rows=lambda *a, **kw: [
            Row(
                id=uuid4(),
                kind="issue",
                data={"key": "PAY-1", "title": "Gateway keys", "status": "Blocked"},
            )
        ],
        write=lambda sql, **kw: writes.append(kw),
    )
    populate(w, uuid4())
    assert len(writes) == 1
    assert "PAY-1" in writes[0]["body"]
    assert "Gateway keys" in writes[0]["body"]


def test_openai_embedding_provider_selection(monkeypatch):
    from types import SimpleNamespace

    from app.search import encoder

    monkeypatch.setenv("MODEL_PROVIDER", "mock")
    monkeypatch.setenv("EXTERNAL_AI_ENABLED", "false")
    assert encoder.active_manifest() == encoder.MANIFEST

    monkeypatch.setenv("MODEL_PROVIDER", "openai")
    monkeypatch.setenv("EXTERNAL_AI_ENABLED", "true")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-only")
    monkeypatch.setenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small")
    monkeypatch.delenv("CI", raising=False)

    live_manifest = encoder.active_manifest()
    assert live_manifest != encoder.MANIFEST

    stub_vec = [0.1] * encoder.DIM
    monkeypatch.setattr(
        encoder,
        "_openai_embed",
        lambda text, model, dims, api_key, base_url=None: SimpleNamespace(
            data=[SimpleNamespace(embedding=stub_vec)]
        ),
    )
    vec = encoder.embed("gateway key rotation")
    assert len(vec) == encoder.DIM
    assert vec == stub_vec


def test_gemini_embedding_provider_selection(monkeypatch):
    from types import SimpleNamespace

    from app.search import encoder

    monkeypatch.setenv("MODEL_PROVIDER", "gemini")
    monkeypatch.setenv("EXTERNAL_AI_ENABLED", "true")
    monkeypatch.setenv("GEMINI_API_KEY", "AIza-test-only")
    monkeypatch.setenv("GEMINI_EMBEDDING_MODEL", "gemini-embedding-001")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("CI", raising=False)

    assert encoder.active_manifest() != encoder.MANIFEST
    stub_vec = [0.2] * encoder.DIM
    monkeypatch.setattr(
        encoder,
        "_openai_embed",
        lambda text, model, dims, api_key, base_url=None: SimpleNamespace(
            data=[SimpleNamespace(embedding=stub_vec)]
        ),
    )
    assert encoder.embed("gemini vector test") == stub_vec
