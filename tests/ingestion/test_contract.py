from dataclasses import replace
from uuid import uuid4

import pytest

from app.connectors.simulated import SELECTORS, Invalid
from app.ingestion.service import Batch, Failure, Plan, prepare
from app.ingestion.storage import Artifacts


def initial(scenario, provider):
    return Plan(uuid4(), scenario, provider, SELECTORS[provider], 0, {}, 0)


def test_storage(tmp_path):
    store = Artifacts(tmp_path, uuid4())
    key = store.put(b"page")
    assert store.get(key) == b"page" and store.verify(key)
    (store.folder / key).write_bytes(b"broken")
    assert not store.verify(key)
    with pytest.raises(Invalid):
        store.put(b"page")


@pytest.mark.parametrize("provider", ["jira", "slack", "meet"])
def test_normalization(tmp_path, monkeypatch, provider):
    monkeypatch.setenv("ARTIFACT_ROOT", str(tmp_path))
    p = initial("S03", provider)
    items = []
    while True:
        page = prepare(p)
        assert isinstance(page, Batch)
        items.extend(item for item, _ in page.items)
        if page.position == page.total:
            break
        p = replace(p, tokens=page.tokens, position=page.position)
    if provider == "jira":
        assert (
            next(i for i in items if i.kind == "issue").data["text"]
            == "Confirm gateway keys before release."
        )
    elif provider == "slack":
        message = next(i for i in items if i.kind == "message")
        assert (
            message.external == "1796115100.000001" and message.event.microsecond == 1
        )
    else:
        turn = next(i for i in items if i.kind == "turn")
        assert turn.principal == "conferenceRecords/M/participants/P1"
        assert turn.event.isoformat() == "2026-12-01T09:03:00+00:00"


def test_failure_contract(tmp_path, monkeypatch):
    monkeypatch.delenv("ARTIFACT_ROOT", raising=False)
    p = initial("S26", "jira")
    assert prepare(p) == Failure("storage_unconfigured")
    monkeypatch.setenv("ARTIFACT_ROOT", str(tmp_path))
    assert prepare(p) == prepare(replace(p, position=1)) == Failure("invalid_page")
    assert prepare(replace(p, selector="other")) == Failure("source_revoked")
    p = initial("S25", "jira")
    assert prepare(p) == Failure("source_unavailable", 3)
    assert isinstance(prepare(replace(p, failures=3)), Batch)


def test_concurrent_publish(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    store = Artifacts(tmp_path, uuid4())
    with ThreadPoolExecutor(6) as pool:
        for i in range(20):
            keys = set(pool.map(store.put, [bytes([i]) * 4096] * 6))
            assert len(keys) == 1 and store.verify(keys.pop())
    assert len(list(store.folder.iterdir())) == 20
