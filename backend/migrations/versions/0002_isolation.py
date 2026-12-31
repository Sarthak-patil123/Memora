"""Narrow project scope. Membership changes await the authorization service."""

from alembic import op

revision = "0002"
down_revision = "0001"

ORG = "nullif(current_setting('memora.org',true),'')::uuid"
PROJECT = "nullif(current_setting('memora.project',true),'')::uuid"
ACTOR = "nullif(current_setting('memora.actor',true),'')::uuid"

# Dependencies run in one direction, avoiding recursive RLS evaluation.
POLICIES = {
    "users": f"id={ACTOR} AND active",
    "org_members": f"""org={ORG} AND active AND user_id={ACTOR}
        AND EXISTS (SELECT FROM users WHERE id=org_members.user_id)""",
    "orgs": f"""id={ORG} AND EXISTS (
        SELECT FROM org_members WHERE org=orgs.id)""",
    "project_members": f"""org={ORG} AND project={PROJECT} AND active
        AND EXISTS (SELECT FROM org_members WHERE id=project_members.member)""",
    "projects": f"""org={ORG} AND id={PROJECT}
        AND EXISTS (SELECT FROM project_members WHERE project=projects.id)""",
}


def upgrade() -> None:
    for table, predicate in POLICIES.items():
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY scoped ON {table}
            USING ({predicate}) WITH CHECK ({predicate})""")
        columns = " (id, active)" if table == "users" else ""
        op.execute(f"GRANT SELECT{columns} ON {table} TO memora_app")


def downgrade() -> None:
    for table in reversed(POLICIES):
        op.execute(f"REVOKE SELECT ON {table} FROM memora_app")
        op.execute(f"DROP POLICY scoped ON {table}")
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
