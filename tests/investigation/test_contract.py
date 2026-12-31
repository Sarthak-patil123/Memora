from datetime import UTC, datetime

from app.investigation.graph import Budget


def test_expired_checkpoint():
    now = datetime.now(UTC)
    assert Budget(deadline=now).stop(now) == "expired"


def test_caps():
    from datetime import timedelta

    now = datetime.now(UTC)
    deadline = now + timedelta(seconds=40)
    for step in range(5):
        if Budget(deadline, step, step, step * 1100).stop(now):
            break
    assert step == 4
    assert Budget(deadline, calls=6).stop(now) == "limit"
    assert Budget(deadline, tokens=4901).stop(now) == "limit"


def test_read_only_contract(monkeypatch):
    from uuid import uuid4

    import pytest
    from pydantic import ValidationError

    from app.investigation.tools import Denied, ReadTools, Request, route

    entity = uuid4()
    assert route("PAY-1 status") is None
    assert route("trace PAY-1 dependency chain") == "PAY-1"
    assert route("trace PAY-1 and PAY-2 dependency chain") is None
    for tool, extra in [("write", {}), ("history", {"org": uuid4()})]:
        with pytest.raises(ValidationError):
            Request(tool=tool, entity=entity, **extra)
    monkeypatch.setattr(
        "app.investigation.tools.project", lambda *_: pytest.fail("dispatched")
    )
    tools = object.__new__(ReadTools)
    tools.allowed = set()
    with pytest.raises(Denied):
        tools.invoke(Request(tool="history", entity=entity))
