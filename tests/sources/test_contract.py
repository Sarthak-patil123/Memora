import json
from pathlib import Path

import pytest

from app.connectors.simulated import Invalid, Revoked, decode
from simulation.replay import SCENARIOS, compare, replay


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_dual_transport(scenario):
    result = compare(scenario)
    expected = json.loads(
        (
            Path(__file__).parents[2]
            / "backend"
            / "simulation"
            / "expected"
            / f"{scenario}.json"
        ).read_text()
    )
    assert [
        list(step.ids) if step.error is None else step.error for step in result.events
    ] == expected["deliveries"]
    assert result.digest == replay(scenario, "file").digest


def test_bad_pages():
    for body in (
        b"{",
        b'{"issues":[{"id":"1"}],"isLast":true}',
        b'{"issues":[],"isLast":false}',
    ):
        with pytest.raises(Invalid):
            decode("jira", "issues", body)
    with pytest.raises(Revoked):
        decode("slack", "history", b'{"ok":false,"error":"not_authed"}')


def test_unlisted_scenario():
    with pytest.raises(Invalid):
        replay("../unknown", "file")
