"""Simulated installations and project selections. No credential fields."""

from alembic import op

revision = "0005"
down_revision = "0004"
ORG = "nullif(current_setting('memora.org',true),'')::uuid"
PROJECT = "nullif(current_setting('memora.project',true),'')::uuid"


def upgrade() -> None:
    op.execute("""INSERT INTO role_permissions VALUES
        ('org','admin','connections.manage'),('project','owner','sources.select')""")
    op.execute("""CREATE TABLE connections(
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        org uuid NOT NULL REFERENCES orgs,
        provider text NOT NULL CHECK(provider IN ('jira','slack','meet')),
        scenario text NOT NULL CHECK(scenario ~ '^S[0-9]{2}$'),
        active boolean NOT NULL DEFAULT true,
        created_at timestamptz NOT NULL DEFAULT now(),
        lock_version bigint NOT NULL DEFAULT 0 CHECK(lock_version>=0),
        UNIQUE(org,id))""")
    op.execute(
        "CREATE UNIQUE INDEX active_install ON connections(org,provider) WHERE active"
    )
    op.execute("""CREATE TABLE scopes(
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        org uuid NOT NULL, project uuid NOT NULL, connection uuid NOT NULL,
        selector text NOT NULL CHECK(btrim(selector)<>''),
        created_at timestamptz NOT NULL DEFAULT now(),
        lock_version bigint NOT NULL DEFAULT 0 CHECK(lock_version>=0),
        last_ok timestamptz, error text,
        FOREIGN KEY(org,project) REFERENCES projects(org,id),
        FOREIGN KEY(org,connection) REFERENCES connections(org,id),
        UNIQUE(org,project,id), UNIQUE(org,project,connection,selector))""")
    op.execute("CREATE INDEX scope_connection ON scopes(org,connection)")
    for table, scope in (
        ("connections", f"org={ORG}"),
        ("scopes", f"org={ORG} AND project={PROJECT}"),
    ):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        predicate = (
            f"({scope}) AND nullif(current_setting('memora.actor',true),'') IS NOT NULL"
        )
        op.execute(
            f"CREATE POLICY selected ON {table} TO memora_access USING ({predicate}) WITH CHECK ({predicate})"
        )
        op.execute(f"GRANT SELECT,INSERT ON {table} TO memora_access")
    op.execute("GRANT UPDATE(active,lock_version) ON connections TO memora_access")


def downgrade() -> None:
    op.drop_table("scopes")
    op.drop_table("connections")
    op.execute(
        "DELETE FROM role_permissions WHERE action IN ('connections.manage','sources.select')"
    )
