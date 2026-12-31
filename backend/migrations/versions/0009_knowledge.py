"""Evidence-bearing assertions and append-only timeline generations."""

from alembic import op

revision = "0009"
down_revision = "0008"

tables = {
    "entities": """record uuid NOT NULL UNIQUE,stable_key text NOT NULL,kind text NOT NULL,
FOREIGN KEY(org,project,record) REFERENCES records(org,project,id)""",
    "evidence": """revision uuid NOT NULL,excerpt text NOT NULL, start_pos integer NOT NULL DEFAULT 0,
stop_pos integer NOT NULL,quote_hash text NOT NULL, CHECK(start_pos>=0 AND stop_pos=start_pos+char_length(excerpt) AND stop_pos>start_pos),
FOREIGN KEY(org,project,revision) REFERENCES revisions(org,project,id)""",
    "assertions": """entity uuid NOT NULL,field text NOT NULL,value text,origin text NOT NULL CHECK(origin IN ('jira','human','report','candidate')),
event_at timestamptz NOT NULL,evidence uuid NOT NULL,target uuid,author uuid REFERENCES users,verified boolean NOT NULL DEFAULT false,
CHECK((origin='human')=(author IS NOT NULL)), UNIQUE(entity,id),
FOREIGN KEY(org,project,entity) REFERENCES entities(org,project,id),
FOREIGN KEY(org,project,evidence) REFERENCES evidence(org,project,id),
FOREIGN KEY(org,project,target) REFERENCES entities(org,project,id)""",
    "generations": """entity uuid NOT NULL,seq bigint NOT NULL CHECK(seq>0),digest text NOT NULL,UNIQUE(entity,seq),UNIQUE(entity,id),
FOREIGN KEY(org,project,entity) REFERENCES entities(org,project,id)""",
    "versions": """entity uuid NOT NULL,generation uuid NOT NULL,field text NOT NULL,
valid_from timestamptz NOT NULL,valid_to timestamptz,value text,label text NOT NULL,basis uuid[] NOT NULL,
CHECK(cardinality(basis)>0 AND (valid_to IS NULL OR valid_to>valid_from)),UNIQUE(generation,field,valid_from),
FOREIGN KEY(org,project,entity) REFERENCES entities(org,project,id),
FOREIGN KEY(entity,generation) REFERENCES generations(entity,id)""",
    "conflicts": """entity uuid NOT NULL,left_id uuid NOT NULL,right_id uuid NOT NULL,
CHECK(left_id<right_id),UNIQUE(left_id,right_id),
FOREIGN KEY(org,project,entity) REFERENCES entities(org,project,id),
FOREIGN KEY(entity,left_id) REFERENCES assertions(entity,id),FOREIGN KEY(entity,right_id) REFERENCES assertions(entity,id)""",
    "reviews": """assertion uuid NOT NULL,conflict uuid UNIQUE,reviewer uuid NOT NULL REFERENCES users,
reason text NOT NULL,version integer NOT NULL DEFAULT 0,state text NOT NULL DEFAULT 'open' CHECK(state IN ('open','resolved')),
FOREIGN KEY(org,project,assertion) REFERENCES assertions(org,project,id),
FOREIGN KEY(org,project,conflict) REFERENCES conflicts(org,project,id)""",
    "corrections": """review uuid NOT NULL UNIQUE,replacement uuid NOT NULL UNIQUE,author uuid NOT NULL REFERENCES users,reason text NOT NULL,
FOREIGN KEY(org,project,review) REFERENCES reviews(org,project,id),
FOREIGN KEY(org,project,replacement) REFERENCES assertions(org,project,id)""",
}


def upgrade() -> None:
    for name in ("records", "revisions"):
        op.execute(f"ALTER TABLE {name} ADD UNIQUE(org,project,id)")
    for name, columns in tables.items():
        op.execute(f"""CREATE TABLE {name}(id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        org uuid NOT NULL,project uuid NOT NULL,created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        UNIQUE(org,project,id),FOREIGN KEY(org,project) REFERENCES projects(org,id),{columns})""")
        op.execute(f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {name} FORCE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY scoped ON {name} TO memora_access USING(
        org=nullif(current_setting('memora.org',true),'')::uuid AND project=nullif(current_setting('memora.project',true),'')::uuid
        AND nullif(current_setting('memora.actor',true),'') IS NOT NULL)""")
        op.execute(f"GRANT SELECT,INSERT ON {name} TO memora_access")
    op.execute("GRANT UPDATE(stable_key) ON entities TO memora_access")
    op.execute("GRANT UPDATE(state,version,reviewer) ON reviews TO memora_access")
    op.execute("CREATE INDEX knowledge_history ON generations(entity,created_at DESC)")
    op.execute("CREATE INDEX evidence_revision ON evidence(revision)")
    op.execute("CREATE INDEX review_queue ON reviews(org,project,reviewer,state)")
    op.execute("CREATE INDEX assertion_history ON assertions(entity,field,event_at)")
    op.execute(
        "CREATE UNIQUE INDEX one_open_review ON reviews(assertion) WHERE conflict IS NULL AND state='open'"
    )


def downgrade() -> None:
    for name in reversed(tables):
        op.drop_table(name)
    for name in ("revisions", "records"):
        op.execute(f"ALTER TABLE {name} DROP CONSTRAINT {name}_org_project_id_key")
