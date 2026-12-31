from datetime import UTC, datetime, timedelta
from itertools import permutations

from app.knowledge.reducer import Fact, reduce_history

T = datetime(2026, 12, 1, tzinfo=UTC)


def test_unverified_owner():
    intervals, _ = reduce_history([Fact("a", "owner", "Sam", T, "jira")])
    assert intervals[0].label == "unverified"
    assert intervals[0].value is None


def test_permutations():
    events = [
        Fact("a", "status", "Done", T, "jira"),
        Fact("b", "status", "Reopened", T + timedelta(minutes=1), "jira"),
        Fact("c", "status", "Blocked", T - timedelta(days=1), "jira"),
    ]
    for order in permutations(events):
        intervals, pairs = reduce_history(order)
        assert [i.value for i in intervals] == ["Blocked", "Done", "Reopened"]
        assert intervals[1].stop == intervals[2].start and not pairs


def test_tie():
    for order in permutations(
        [
            Fact("b", "status", "Done", T, "jira"),
            Fact("a", "status", "Blocked", T, "jira"),
        ]
    ):
        intervals, pairs = reduce_history(order)
        assert pairs == [("a", "b")]
        assert intervals[0].label == "conflicting" and intervals[0].value is None


def test_new_evidence_after_correction():
    events = [
        Fact("a", "status", "Done", T, "human"),
        Fact("b", "status", "Reopened", T + timedelta(hours=1), "jira"),
    ]
    intervals, pairs = reduce_history(events)
    assert pairs == [("a", "b")] and intervals[-1].label == "conflicting"
    assert intervals[-1].value == "Reopened"


def test_pending_transcript(tmp_path, monkeypatch):
    from uuid import uuid4

    from app.ingestion.service import Failure, Plan, prepare

    monkeypatch.setenv("ARTIFACT_ROOT", str(tmp_path))
    plan = Plan(uuid4(), "S21", "meet", "conferenceRecords/M", 0, {}, 0)
    assert prepare(plan) == Failure("transcript_pending")
