"""Private, ordered conversation turns and their source references."""

from alembic import op

revision = "0011"
down_revision = "0010"


def upgrade() -> None:
    op.execute("""ALTER TABLE jobs DROP CONSTRAINT jobs_kind_check,
    ADD CONSTRAINT jobs_kind_check CHECK((kind IN ('probe','ask') AND source IS NULL) OR
    (kind IN ('sync','extract') AND source IS NOT NULL)), ADD UNIQUE(org,project,actor,id)""")
    for name, columns in {
        "conversations": "title varchar(120) NOT NULL CHECK(btrim(title)<>'')",
        "messages": """thread uuid NOT NULL,seq integer NOT NULL CHECK(seq>0),job uuid NOT NULL,
        role text NOT NULL CHECK(role IN ('question','answer')),body jsonb NOT NULL,
        UNIQUE(thread,seq),UNIQUE(job,role),
        FOREIGN KEY(org,project,owner,thread) REFERENCES conversations(org,project,owner,id),
        FOREIGN KEY(org,project,owner,job) REFERENCES jobs(org,project,actor,id)""",
        "message_refs": """message uuid NOT NULL,revision uuid NOT NULL,UNIQUE(message,revision),
        FOREIGN KEY(org,project,owner,message) REFERENCES messages(org,project,owner,id),
        FOREIGN KEY(org,project,revision) REFERENCES revisions(org,project,id)""",
    }.items():
        op.execute(f"""CREATE TABLE {name}(id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        org uuid NOT NULL,project uuid NOT NULL,owner uuid NOT NULL REFERENCES users,
        created_at timestamptz NOT NULL DEFAULT clock_timestamp(),UNIQUE(org,project,owner,id),
        FOREIGN KEY(org,project) REFERENCES projects(org,id),{columns})""")
        op.execute(f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {name} FORCE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY private ON {name} TO memora_access USING(
        org=nullif(current_setting('memora.org',true),'')::uuid
        AND project=nullif(current_setting('memora.project',true),'')::uuid
        AND owner=nullif(current_setting('memora.actor',true),'')::uuid)""")
        op.execute(f"GRANT SELECT,INSERT ON {name} TO memora_access")
    op.execute("GRANT UPDATE(title) ON conversations TO memora_access")
    op.execute(
        "CREATE INDEX private_threads ON conversations(org,project,owner,created_at DESC)"
    )
    op.execute("CREATE INDEX cited_revision ON message_refs(revision)")


def downgrade() -> None:
    for name in ("message_refs", "messages", "conversations"):
        op.drop_table(name)
    for name in ("attempts", "outbox"):
        op.execute(
            f"DELETE FROM {name} WHERE job IN (SELECT id FROM jobs WHERE kind='ask')"
        )
    op.execute("DELETE FROM jobs WHERE kind='ask'")
    op.execute("""ALTER TABLE jobs DROP CONSTRAINT jobs_org_project_actor_id_key,DROP CONSTRAINT jobs_kind_check,
    ADD CONSTRAINT jobs_kind_check CHECK((kind='probe' AND source IS NULL) OR
    (kind IN ('sync','extract') AND source IS NOT NULL))""")
