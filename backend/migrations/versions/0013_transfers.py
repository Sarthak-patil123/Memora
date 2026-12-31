"""Immutable transfer versions and explicit release events."""

from alembic import op

revision = "0013"
down_revision = "0012"

tables = {
    "transitions": """kind text NOT NULL CHECK(kind IN ('temporary','permanent')),
outgoing uuid NOT NULL,incoming uuid,starts date NOT NULL,ends date,
CHECK(outgoing<>incoming),CHECK((ends IS NULL AND kind='permanent') OR (ends IS NOT NULL AND ends>starts)),
FOREIGN KEY(org,project,outgoing) REFERENCES project_members(org,project,id),
FOREIGN KEY(org,project,incoming) REFERENCES project_members(org,project,id)""",
    "handovers": """transition uuid UNIQUE NOT NULL CHECK(id=transition),
FOREIGN KEY(org,project,transition) REFERENCES transitions(org,project,id)""",
    "draft_requests": """transfer uuid NOT NULL,job uuid NOT NULL UNIQUE,
cutoff timestamptz NOT NULL,digest text NOT NULL,base integer NOT NULL CHECK(base>=0), UNIQUE(org,project,transfer,id),
FOREIGN KEY(org,project,transfer) REFERENCES handovers(org,project,id),
FOREIGN KEY(org,project,actor,job) REFERENCES jobs(org,project,actor,id)""",
    "snapshots": """transfer uuid NOT NULL,seq integer NOT NULL CHECK(seq>0),
request uuid NOT NULL,body jsonb NOT NULL,reason text,UNIQUE(transfer,seq),
FOREIGN KEY(org,project,transfer) REFERENCES handovers(org,project,id),
FOREIGN KEY(org,project,transfer,request) REFERENCES draft_requests(org,project,transfer,id)""",
    "snapshot_refs": """snapshot uuid NOT NULL,version uuid NOT NULL,UNIQUE(snapshot,version),
FOREIGN KEY(org,project,snapshot) REFERENCES snapshots(org,project,id),
FOREIGN KEY(org,project,version) REFERENCES versions(org,project,id)""",
    "approvals": """snapshot uuid NOT NULL,action text NOT NULL CHECK(action IN ('approve','publish','ack')),
decision text,CHECK((action='approve' AND decision IS NOT NULL AND decision IN ('confirmed','mark_unknown')) OR (action<>'approve' AND decision IS NULL)),UNIQUE(snapshot,action),FOREIGN KEY(org,project,snapshot) REFERENCES snapshots(org,project,id)""",
}


def upgrade() -> None:
    op.execute("""ALTER TABLE jobs DROP CONSTRAINT jobs_kind_check,
    ADD CONSTRAINT jobs_kind_check CHECK((kind IN ('probe','ask','draft') AND source IS NULL) OR
    (kind IN ('sync','extract') AND source IS NOT NULL))""")
    for name, columns in tables.items():
        op.execute(f"""CREATE TABLE {name}(id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        org uuid NOT NULL,project uuid NOT NULL,actor uuid NOT NULL REFERENCES users,
        created_at timestamptz NOT NULL DEFAULT clock_timestamp(),UNIQUE(org,project,id),
        FOREIGN KEY(org,project) REFERENCES projects(org,id),{columns})""")
        op.execute(f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {name} FORCE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY scoped ON {name} TO memora_access USING(
        org=nullif(current_setting('memora.org',true),'')::uuid AND project=nullif(current_setting('memora.project',true),'')::uuid)
        WITH CHECK(org=nullif(current_setting('memora.org',true),'')::uuid AND project=nullif(current_setting('memora.project',true),'')::uuid AND actor=nullif(current_setting('memora.actor',true),'')::uuid)""")
        op.execute(f"GRANT SELECT,INSERT ON {name} TO memora_access")


def downgrade() -> None:
    for name in reversed(tables):
        op.drop_table(name)
    op.execute("""ALTER TABLE jobs DROP CONSTRAINT jobs_kind_check,
    ADD CONSTRAINT jobs_kind_check CHECK((kind IN ('probe','ask') AND source IS NULL) OR
    (kind IN ('sync','extract') AND source IS NOT NULL))""")
