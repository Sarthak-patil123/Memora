from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.handover.service import require_audience


def test_changed_audience():
    expected = uuid4()
    require_audience(expected, expected)
    with pytest.raises(HTTPException) as exc:
        require_audience(expected, uuid4())
    assert exc.value.status_code == 409


def test_three_issues_one_responsibility_and_one_dependency(monkeypatch):
    from datetime import UTC, datetime
    from types import SimpleNamespace as Row

    from app.handover import service

    now = datetime.now(UTC)
    member, other = uuid4(), uuid4()
    records = []
    versions = []

    def fact(key, field, value, target=None):
        record = Row(
            id=uuid4(),
            member=member if value == str(member) else other,
            target=target,
            stable_key=key,
            excerpt=value,
            revision=uuid4(),
            event_at=now,
        )
        records.append(record)
        versions.append(
            Row(
                id=uuid4(),
                basis=[record.id],
                field=field,
                value=value,
                label="confirmed",
                entity=key,
                valid_from=now,
            )
        )

    fact("PAY-1", "owner", str(member))
    fact("PAY-1", "depends_on", "PAY-2", "PAY-2")
    fact("PAY-2", "status", "Blocked")
    fact("PAY-3", "owner", str(other))
    fact("PAY-3", "status", "Done")
    monkeypatch.setattr(service, "visible", lambda w: records)
    monkeypatch.setattr(service, "roster", lambda w: [Row(id=member, role="member")])
    w = Row(
        rows=lambda sql: (
            versions
            if "generations" in sql
            else [
                {
                    "provider": "jira",
                    "selector": "PAY",
                    "last_ok": now,
                    "available": True,
                }
            ]
        ),
        required=lambda sql: {"project": 1, "organization": 1},
    )
    doc = service.projection(
        w, Row(outgoing=member, incoming=None, kind="temporary", starts=now, ends=now)
    )
    assert "PAY-1" in str(doc["sections"]["Responsibilities"])
    assert "PAY-2" in str(doc["sections"]["Blocked"])
    assert "PAY-3" not in str(doc)
    assert doc["coverage"][0]["available"]
