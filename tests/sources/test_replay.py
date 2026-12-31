from datetime import timedelta

import pytest

from app.connectors.simulated import Invalid, Revoked
from simulation.replay import MockConnector, Step, compare, fixture, load, replay, run


def test_pagination_and_watermark():
    result = compare("S04")
    first, last, edited = result.events
    assert first.next_cursor == last.cursor == "J2"
    assert first.ids == edited.ids and first.payload_hash != edited.payload_hash
    assert replay("S04", "http", last.at).events == [edited]
    assert replay("S04", "file", edited.at).events == []


def test_deterministic_failures_and_duplicates():
    steps = compare("S25").events
    assert [e.status for e in steps] == [429, 503, None, 200, 200]
    assert (steps[1].at - steps[0].at) == timedelta(seconds=steps[0].retry_after)
    repeated = compare("S24").events
    assert repeated[0].payload_hash == repeated[1].payload_hash
    assert repeated[-1].ids == repeated[-2].ids
    assert repeated[-1].at > repeated[-2].at


def test_missing_page_and_selector():
    scenario = load("S04")
    step = scenario.steps.pop(0)
    with pytest.raises(Invalid):
        run(scenario)
    adapter = MockConnector(step, 0, scenario.clock, None)
    with pytest.raises(Revoked):
        adapter.page("OTHER", "issues")
    with pytest.raises(Invalid):
        adapter.page("PAY", "issues", "unknown")
    assert adapter.page("PAY", "issues").items[0]["key"] == "PAY-1"


def test_manifest_file_boundary():
    with pytest.raises(Invalid):
        fixture(Step(provider="jira", stream="issues", at=0, file="slack/first.json"))


def test_reordered_delivery_retains_provider_time():
    s = load("S07")
    items = [
        MockConnector(step, i, s.clock, None).page("PAY", "issues").items[0]
        for i, step in enumerate(s.steps[:2])
    ]
    assert items[0]["fields"]["updated"] > items[1]["fields"]["updated"]
    assert items[0]["fields"]["status"]["name"] == "Reopened"
