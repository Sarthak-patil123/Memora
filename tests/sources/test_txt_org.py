from pathlib import Path

import pytest

from app.connectors.simulated import Invalid
from app.connectors.txt_org import TxtOrgConnector


def test_txt_org_parses_all_streams():
    root = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "org_sim"
    connector = TxtOrgConnector(root)
    manifest = connector.manifest()
    assert manifest.org_name == "Acme Payments (Sim)"
    assert manifest.project_key == "PAY"

    meetings = connector.page("meetings", cursor=0, limit=3)
    assert len(meetings.items) == 3
    assert meetings.next_cursor == 3
    assert meetings.items[0].kind == "turn"
    assert meetings.items[0].principal == "alice"

    slack = connector.page("slack", cursor=0, limit=10)
    assert len(slack.items) == 3
    assert slack.items[0].kind == "message"

    jira = connector.page("jira", cursor=0, limit=10)
    assert len(jira.items) == 3
    assert jira.items[0].kind == "issue"
    assert jira.items[0].data["key"] == "PAY-101"
    assert jira.items[0].data["depends_on"] == "PAY-102"


def test_txt_org_rejects_malformed_and_traversal(tmp_path: Path):
    (tmp_path / "org.json").write_text(
        '{"org_name":"Test","project_key":"PAY","project_name":"P","members":[],"streams":{"meetings":["../secret.txt"],"slack":[],"jira":[]}}',
        encoding="utf-8",
    )
    connector = TxtOrgConnector(tmp_path)
    with pytest.raises(Invalid):
        connector.page("meetings")

    bad_file = tmp_path / "bad.txt"
    bad_file.write_text("not a valid timestamp line\n", encoding="utf-8")
    (tmp_path / "org.json").write_text(
        '{"org_name":"Test","project_key":"PAY","project_name":"P","members":[],"streams":{"meetings":["bad.txt"],"slack":[],"jira":[]}}',
        encoding="utf-8",
    )
    with pytest.raises(Invalid):
        connector.page("meetings")
