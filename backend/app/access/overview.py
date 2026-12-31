"""Per-request project overview read model.

Never count records before checking row-level visibility.
"""

from collections import defaultdict
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import RowMapping

from app.access.service import Workspace
from app.knowledge.reducer import reduce_history
from app.knowledge.service import facts, queue, visible

_STATUS_CATEGORY_MAP = {
    "Done": "Completed",
    "Closed": "Completed",
    "Resolved": "Completed",
    "In Progress": "In progress",
    "Reopened": "In progress",
    "Blocked": "Blocked",
    "Open": "Pending",
    "To Do": "Pending",
    "Pending": "Pending",
}


def _classify_task_status(status_label: str | None, status_value: str | None) -> str:
    """Map a confirmed status assertion to an overview dashboard bucket."""
    if status_label != "confirmed":
        return "Uncertain"
    return _STATUS_CATEGORY_MAP.get(status_value or "", "Uncertain")


def summary(workspace: Workspace, member: RowMapping) -> dict[str, Any]:
    """Build the scoped capability flags and project dashboard summary."""
    actions = {
        row.action
        for row in workspace.rows(
            """SELECT action FROM role_permissions WHERE level='project' AND role=:role
            UNION SELECT action FROM project_grants
            WHERE member=:mid AND expires>clock_timestamp()""",
            role=member.role,
            mid=member.id,
        )
    }
    result: dict[str, Any] = {
        "capabilities": sorted(actions),
        "manage": "members.manage" in actions,
        "dashboard": None,
    }
    if "tasks.read" not in actions:
        return result

    now = datetime.now(UTC)
    entity_rows: dict[UUID, list[RowMapping]] = defaultdict(list)
    for row in visible(workspace, effective=now):
        entity_rows[row.entity].append(row)

    counts = dict.fromkeys(
        ["Completed", "In progress", "Pending", "Blocked", "Uncertain"], 0
    )
    activity: list[dict[str, Any]] = []

    for rows in entity_rows.values():
        current = {
            version.field: version
            for version in reduce_history(facts(rows))[0]
            if version.stop is None
        }
        for field, version in current.items():
            if field in {"owner", "title"}:
                continue
            activity.append(
                {
                    "key": rows[0].stable_key,
                    "field": field,
                    "value": version.value,
                    "label": version.label,
                    "date": version.start,
                    "id": version.basis[0],
                }
            )
        if rows[0].kind != "issue":
            continue
        status = current.get("status")
        category = _classify_task_status(
            status.label if status else None,
            status.value if status else None,
        )
        counts[category] += 1

    clocks = [
        dict(row)
        for row in workspace.rows(
            """SELECT c.provider, s.last_ok,
            CASE WHEN s.error IS NOT NULL THEN 'Needs attention'
                 WHEN s.last_ok IS NULL THEN 'Not synchronized'
                 WHEN s.last_ok < now() - interval '24 hours' THEN 'Stale'
                 ELSE 'Current' END AS state
            FROM scopes s JOIN connections c ON c.id = s.connection
            WHERE c.active AND s.project = :project
            ORDER BY c.provider, s.id""",
        )
    ]

    team_total = workspace.required(
        """SELECT count(*) AS total FROM project_members p
        JOIN org_members m ON m.id = p.member
        JOIN users u ON u.id = m.user_id
        WHERE p.project = :project AND p.active AND m.active AND u.active""",
    ).total

    upcoming_total = (
        workspace.required(
            "SELECT count(*) AS total FROM transitions WHERE starts >= current_date"
        ).total
        if member.role == "owner"
        else 0
    )

    result["dashboard"] = {
        "counts": counts,
        "sources": clocks,
        "team": team_total,
        "reviews": (
            sum(item.state == "open" for item in queue(workspace))
            if "jobs.operate" in actions
            else 0
        ),
        "upcoming": upcoming_total,
        "activity": sorted(activity, key=lambda item: item["date"], reverse=True),
    }
    return result
