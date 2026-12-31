"""Scoped simulation runs and immutable source history."""

from alembic import op

revision = "0007"
down_revision = "0006"

tables = {
    "artifacts": """digest text NOT NULL, size integer NOT NULL CHECK(size BETWEEN 1 AND 1048576), UNIQUE(source,digest)""",
    "records": """kind text NOT NULL, external text NOT NULL, UNIQUE(source,kind,external)""",
    "identities": """external text NOT NULL, UNIQUE(source,external)""",
    "mappings": """identity uuid NOT NULL, member uuid NOT NULL, verified_by uuid NOT NULL REFERENCES users,
valid_from timestamptz NOT NULL DEFAULT now(),valid_to timestamptz CHECK(valid_to>valid_from),
FOREIGN KEY(source,identity) REFERENCES identities(source,id),
FOREIGN KEY(org,project,member) REFERENCES project_members(org,project,id)""",
    "revisions": """record uuid NOT NULL, artifact uuid NOT NULL, principal uuid, digest text NOT NULL,
event_at timestamptz NOT NULL, payload jsonb NOT NULL, deleted boolean NOT NULL,
UNIQUE(record,digest), UNIQUE(source,record,id),
FOREIGN KEY(source,record) REFERENCES records(source,id),
FOREIGN KEY(source,artifact) REFERENCES artifacts(source,id),
FOREIGN KEY(source,principal) REFERENCES identities(source,id)""",
    "observations": """revision uuid NOT NULL, parser integer NOT NULL,data jsonb NOT NULL,
UNIQUE(revision,parser),FOREIGN KEY(source,revision) REFERENCES revisions(source,id)""",
    "tasks": """record uuid NOT NULL UNIQUE,revision uuid NOT NULL,
FOREIGN KEY(source,record,revision) REFERENCES revisions(source,record,id)""",
}


def upgrade() -> None:
    op.execute("""ALTER TABLE jobs DROP CONSTRAINT jobs_kind_check,
    ADD COLUMN source uuid, ADD COLUMN position integer NOT NULL DEFAULT 0,
    ADD COLUMN tokens jsonb NOT NULL DEFAULT '{}',
    ADD COLUMN page_failures integer NOT NULL DEFAULT 0,
    ADD FOREIGN KEY(org,project,source) REFERENCES scopes(org,project,id),
    ADD CONSTRAINT jobs_kind_check CHECK((kind='probe' AND source IS NULL) OR (kind='sync' AND source IS NOT NULL))""")
    op.execute("GRANT UPDATE(last_ok,error) ON scopes TO memora_access")
    op.execute(
        "INSERT INTO role_permissions VALUES ('project','owner','tasks.read'),('project','member','tasks.read')"
    )
    for name, columns in tables.items():
        op.execute(f"""CREATE TABLE {name}(
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),org uuid NOT NULL,project uuid NOT NULL,
        source uuid NOT NULL, UNIQUE(source,id),
        FOREIGN KEY(org,project,source) REFERENCES scopes(org,project,id),{columns})""")
        op.execute(f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {name} FORCE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY selected ON {name} TO memora_access USING (
        org=nullif(current_setting('memora.org',true),'')::uuid
        AND project=nullif(current_setting('memora.project',true),'')::uuid
        AND nullif(current_setting('memora.actor',true),'') IS NOT NULL)""")
        op.execute(f"GRANT SELECT,INSERT ON {name} TO memora_access")
    op.execute("REVOKE INSERT ON mappings FROM memora_access")
    op.execute(
        "CREATE UNIQUE INDEX verified_identity ON mappings(identity) WHERE valid_to IS NULL"
    )
    op.execute("GRANT UPDATE(revision) ON tasks TO memora_access")
    op.execute(
        "CREATE INDEX revision_order ON revisions(record,event_at DESC,digest DESC)"
    )
    op.execute("CREATE INDEX project_tasks ON tasks(org,project)")


def downgrade() -> None:
    for name in reversed(tables):
        op.drop_table(name)
    op.execute("DELETE FROM role_permissions WHERE action='tasks.read'")
    op.execute("REVOKE UPDATE(last_ok,error) ON scopes FROM memora_access")
    op.execute(
        "DELETE FROM outbox WHERE job IN (SELECT id FROM jobs WHERE kind='sync')"
    )
    op.execute(
        "DELETE FROM attempts WHERE job IN (SELECT id FROM jobs WHERE kind='sync')"
    )
    op.execute("DELETE FROM jobs WHERE kind='sync'")
    op.execute("""ALTER TABLE jobs DROP CONSTRAINT jobs_kind_check,DROP COLUMN source,
    DROP COLUMN position,DROP COLUMN tokens,DROP COLUMN page_failures,
    ADD CONSTRAINT jobs_kind_check CHECK(kind='probe')""")
