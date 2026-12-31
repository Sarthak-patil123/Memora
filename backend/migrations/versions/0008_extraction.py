"""One bounded proposal execution per job."""

from alembic import op

revision = "0008"
down_revision = "0007"


def upgrade() -> None:
    op.execute("""ALTER TABLE jobs DROP CONSTRAINT jobs_kind_check,DROP CONSTRAINT jobs_state_check,
    ADD CONSTRAINT jobs_kind_check CHECK((kind='probe' AND source IS NULL) OR (kind IN ('sync','extract') AND source IS NOT NULL)),
    ADD CONSTRAINT jobs_state_check CHECK(state IN ('queued','running','retry_wait','paused','failed','succeeded','cancelled')),
    ADD UNIQUE(org,project,source,id)""")
    op.execute("""CREATE FUNCTION default_mock_cap() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN IF NEW.lane='mock' AND NEW.cap=0 AND current_user='memora_access' THEN NEW.cap:=1000000; END IF; RETURN NEW; END $$""")
    for name in ("global_budgets", "budgets"):
        scope = (
            ""
            if name == "global_budgets"
            else "org uuid NOT NULL,project uuid NOT NULL,FOREIGN KEY(org,project) REFERENCES projects(org,id),"
        )
        key = "" if not scope else "org,project,"
        op.execute(f"""CREATE TABLE {name}({scope}period date NOT NULL,lane text NOT NULL CHECK(lane IN ('mock','gpt')),
        cap bigint NOT NULL DEFAULT 0,reserved bigint NOT NULL DEFAULT 0,spent bigint NOT NULL DEFAULT 0,
        CHECK(reserved>=0 AND spent>=0 AND reserved+spent<=cap),PRIMARY KEY({key}period,lane))""")
        op.execute(
            f"CREATE TRIGGER simulation_cap BEFORE INSERT ON {name} FOR EACH ROW EXECUTE FUNCTION default_mock_cap()"
        )
        op.execute(
            f"GRANT SELECT,INSERT({key}period,lane),UPDATE(reserved,spent) ON {name} TO memora_access"
        )
    op.execute("""CREATE TABLE executions(
    org uuid NOT NULL,project uuid NOT NULL,source uuid NOT NULL,job uuid PRIMARY KEY,
    revision uuid NOT NULL,offset_start integer NOT NULL CHECK(offset_start>=0),
    key text NOT NULL UNIQUE,config jsonb NOT NULL,period date,held bigint NOT NULL DEFAULT 0 CHECK(held>=0),
    usage jsonb, UNIQUE(org,project,job),
    FOREIGN KEY(org,project,source,job) REFERENCES jobs(org,project,source,id),
    FOREIGN KEY(source,revision) REFERENCES revisions(source,id))""")
    op.execute("""CREATE TABLE candidates(
    org uuid NOT NULL,project uuid NOT NULL,execution uuid NOT NULL,ordinal integer CHECK(ordinal BETWEEN 0 AND 19),
    body jsonb NOT NULL,PRIMARY KEY(execution,ordinal),
    FOREIGN KEY(org,project,execution) REFERENCES executions(org,project,job))""")
    for name in ("budgets", "executions", "candidates"):
        op.execute(f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {name} FORCE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY scoped ON {name} TO memora_access USING(
        org=nullif(current_setting('memora.org',true),'')::uuid
        AND project=nullif(current_setting('memora.project',true),'')::uuid
        AND nullif(current_setting('memora.actor',true),'') IS NOT NULL)""")
    op.execute("GRANT SELECT,INSERT ON executions,candidates TO memora_access")
    op.execute("GRANT UPDATE(held,period,usage) ON executions TO memora_access")
    op.execute("CREATE INDEX review_list ON executions(org,project,revision)")


def downgrade() -> None:
    for name in ("candidates", "executions", "budgets", "global_budgets"):
        op.drop_table(name)
    op.execute("DROP FUNCTION default_mock_cap()")
    for name in ("outbox", "attempts"):
        op.execute(
            f"DELETE FROM {name} WHERE job IN (SELECT id FROM jobs WHERE kind='extract')"
        )
    op.execute("DELETE FROM jobs WHERE kind='extract'")
    op.execute("""ALTER TABLE jobs DROP CONSTRAINT jobs_kind_check,DROP CONSTRAINT jobs_state_check,
    DROP CONSTRAINT jobs_org_project_source_id_key,
    ADD CONSTRAINT jobs_kind_check CHECK((kind='probe' AND source IS NULL) OR (kind='sync' AND source IS NOT NULL)),
    ADD CONSTRAINT jobs_state_check CHECK(state IN ('queued','running','retry_wait','failed','succeeded','cancelled'))""")
