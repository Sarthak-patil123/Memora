"""Durable probes and an ID-only leased outbox."""

from alembic import op

revision = "0006"
down_revision = "0005"


def upgrade() -> None:
    op.execute("""INSERT INTO role_permissions VALUES
       ('project','owner','jobs.operate'),('project','owner','jobs.submit'),
       ('project','member','jobs.submit')""")
    op.execute("""CREATE TABLE jobs(
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        org uuid NOT NULL, project uuid NOT NULL, actor uuid NOT NULL REFERENCES users,
        trace uuid NOT NULL, kind text NOT NULL DEFAULT 'probe' CHECK(kind='probe'),
        request_key uuid NOT NULL, replay_of uuid, replay_reason varchar(250), effect_key uuid NOT NULL,
        org_epoch bigint NOT NULL, project_epoch bigint NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now(),
        state text NOT NULL DEFAULT 'queued' CHECK(state IN
          ('queued','running','retry_wait','failed','succeeded','cancelled')),
        progress integer NOT NULL DEFAULT 0 CHECK(progress BETWEEN 0 AND 100),
        fence bigint NOT NULL DEFAULT 0, generation bigint NOT NULL DEFAULT 0,
        lease timestamptz, next_at timestamptz NOT NULL DEFAULT now()+interval '90 seconds',
        error text, UNIQUE(org,project,id), UNIQUE(org,project,actor,request_key),
        FOREIGN KEY(org,project) REFERENCES projects(org,id),
        FOREIGN KEY(org,project,replay_of) REFERENCES jobs(org,project,id),
        CHECK((state='running')=(lease IS NOT NULL))
    )""")
    op.execute(
        "CREATE INDEX jobs_ready ON jobs(next_at) WHERE state IN ('queued','retry_wait')"
    )
    op.execute("CREATE INDEX jobs_expired ON jobs(lease) WHERE state='running'")
    op.execute("CREATE INDEX jobs_history ON jobs(org,project,created_at DESC)")
    op.execute("CREATE INDEX jobs_capacity ON jobs(org,state)")
    op.execute("CREATE INDEX jobs_actor ON jobs(actor)")
    for table, columns in {
        "attempts": """fence bigint NOT NULL, started timestamptz NOT NULL DEFAULT now(),
        finished timestamptz, code text, PRIMARY KEY(job,fence)""",
        "outbox": """id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        generation bigint NOT NULL, due timestamptz NOT NULL DEFAULT now(),
        lease timestamptz, ticket uuid, sent timestamptz,
        failures integer NOT NULL DEFAULT 0, UNIQUE(job,generation)""",
        "probe_effects": """effect_key uuid PRIMARY KEY, created_at timestamptz NOT NULL DEFAULT now(),
        UNIQUE(job)""",
    }.items():
        op.execute(f"""CREATE TABLE {table}(
            org uuid NOT NULL, project uuid NOT NULL, job uuid NOT NULL,
            FOREIGN KEY(org,project,job) REFERENCES jobs(org,project,id), {columns})""")
    op.execute("CREATE INDEX outbox_due ON outbox(due,id) WHERE sent IS NULL")
    scope = """org=nullif(current_setting('memora.org',true),'')::uuid
        AND project=nullif(current_setting('memora.project',true),'')::uuid
        AND nullif(current_setting('memora.actor',true),'') IS NOT NULL"""
    for table in ("jobs", "attempts", "outbox", "probe_effects"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY project_jobs ON {table} TO memora_access
                     USING ({scope}) WITH CHECK ({scope})""")
        op.execute(f"GRANT SELECT,INSERT ON {table} TO memora_access")
    op.execute("GRANT UPDATE ON jobs,attempts TO memora_access")
    op.execute("GRANT UPDATE(sent) ON outbox TO memora_access")
    op.execute(
        """GRANT SELECT,UPDATE(lease,ticket,due,sent,failures) ON outbox TO memora_dispatch"""
    )
    op.execute("""CREATE POLICY publication ON outbox TO memora_dispatch
        USING (true) WITH CHECK (true)""")
    # Only routing metadata and aggregate capacity cross the project boundary.
    for table in ("jobs", "outbox"):
        op.execute(
            f"CREATE POLICY routing ON {table} FOR SELECT TO memora_owner USING (true)"
        )
    op.execute("""CREATE FUNCTION job_routes(target uuid)
        RETURNS TABLE(id uuid,org uuid,project uuid,actor uuid,trace uuid)
        LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,public AS $$
          SELECT j.id,j.org,j.project,j.actor,j.trace FROM public.jobs j
          WHERE j.id=target OR (target IS NULL AND (
            (j.state='running' AND j.lease<=now()) OR
            (j.state='retry_wait' AND j.next_at<=now()) OR
            (j.state='queued' AND j.next_at<=now() AND EXISTS (
              SELECT FROM public.outbox o WHERE o.job=j.id AND o.generation=j.generation
              AND o.sent IS NOT NULL AND o.sent<=now()-interval '90 seconds'))))
          ORDER BY j.next_at,j.id LIMIT 50
        $$""")
    op.execute("""CREATE FUNCTION job_count(tenant uuid, phase text) RETURNS bigint
        LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,public AS $$
          SELECT count(*) FROM public.jobs WHERE org=tenant AND state=phase
        $$""")
    for function in ("job_routes(uuid)", "job_count(uuid,text)"):
        op.execute(f"REVOKE ALL ON FUNCTION {function} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION {function} TO memora_access")


def downgrade() -> None:
    op.execute("DROP FUNCTION job_routes(uuid)")
    op.execute("DROP FUNCTION job_count(uuid,text)")
    for table in ("probe_effects", "outbox", "attempts", "jobs"):
        op.drop_table(table)
    op.execute(
        "DELETE FROM role_permissions WHERE action IN ('jobs.submit','jobs.operate')"
    )
