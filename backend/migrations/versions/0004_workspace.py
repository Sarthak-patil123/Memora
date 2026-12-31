"""Workspace roles, management scope and transactional audit."""

from alembic import op

revision = "0004"
down_revision = "0003"

ACTOR = "nullif(current_setting('memora.actor',true),'')::uuid"
ORG = "nullif(current_setting('memora.org',true),'')::uuid"
PROJECT = "nullif(current_setting('memora.project',true),'')::uuid"
# Only the workspace service can use these policies. The read role retains 0002.
POLICY = {
    "users": f"active AND {ACTOR} IS NOT NULL",
    "org_members": f"org={ORG} OR ({ORG} IS NULL AND user_id={ACTOR})",
    "orgs": f"""id={ORG} OR ({ORG} IS NULL AND EXISTS(
        SELECT FROM org_members m WHERE m.org=orgs.id AND m.user_id={ACTOR} AND m.active))""",
    "project_members": f"org={ORG} AND ({PROJECT} IS NULL OR project={PROJECT})",
    "projects": f"""org={ORG} AND ({PROJECT} IS NULL OR id={PROJECT}) AND EXISTS(
        SELECT FROM project_members p JOIN org_members m ON m.id=p.member AND m.org=p.org
        WHERE p.project=projects.id AND p.org=projects.org AND p.active
          AND m.user_id={ACTOR} AND m.active)""",
    "workspace_requests": f"actor={ACTOR}",
    "audit": f"org={ORG} AND (project IS NULL OR project={PROJECT})",
    "project_grants": f"org={ORG} AND ({PROJECT} IS NULL OR project={PROJECT})",
}


def upgrade() -> None:
    op.execute("""CREATE TABLE role_permissions (
        level text NOT NULL, role text NOT NULL, action text NOT NULL,
        PRIMARY KEY(level,role,action))""")
    op.execute("""INSERT INTO role_permissions VALUES
        ('org','admin','members.manage'),('org','admin','project.create'),
        ('org','admin','audit.read'),('org','member','project.list'),
        ('project','owner','members.manage'),('project','owner','grants.manage'),
        ('project','owner','audit.read'),('project','owner','project.read'),
        ('project','member','project.read'),('project','incoming','project.read'),
        ('project','reviewer','project.read')""")
    op.execute("GRANT SELECT ON role_permissions TO memora_access")
    op.execute("""ALTER TABLE org_members ADD role text NOT NULL DEFAULT 'member'
        CHECK(role IN ('admin','member'))""")
    op.execute("""ALTER TABLE project_members ADD role text NOT NULL DEFAULT 'member'
        CHECK(role IN ('owner','member','incoming','reviewer'))""")
    op.execute("""CREATE TABLE workspace_requests (
        actor uuid NOT NULL REFERENCES users, route text NOT NULL, key uuid NOT NULL,
        body_hash bytea NOT NULL, result uuid NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY(actor,route,key))""")
    op.execute("""CREATE TABLE project_grants (
        org uuid NOT NULL, project uuid NOT NULL, member uuid NOT NULL,
        action text NOT NULL CHECK(action='members.manage'),
        expires timestamptz NOT NULL, PRIMARY KEY(org,project,member,action),
        FOREIGN KEY(org,project,member) REFERENCES project_members(org,project,id))""")
    op.execute("""CREATE TABLE audit (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        org uuid NOT NULL REFERENCES orgs, project uuid,
        actor uuid NOT NULL REFERENCES users, action text NOT NULL,
        resource uuid NOT NULL, details jsonb NOT NULL, trace uuid NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now(),
        FOREIGN KEY(org,project) REFERENCES projects(org,id))""")
    op.execute("CREATE INDEX audit_scope ON audit(org,project,created_at,id)")
    op.execute("CREATE INDEX audit_actor ON audit(actor,created_at)")
    op.execute("CREATE INDEX actor_orgs ON org_members(user_id,org) WHERE active")
    op.execute("""GRANT SELECT,INSERT,UPDATE ON orgs,projects,org_members,project_members
        TO memora_access""")
    op.execute("GRANT SELECT(id,active) ON users TO memora_access")
    op.execute("GRANT SELECT,INSERT ON workspace_requests,audit TO memora_access")
    op.execute("GRANT SELECT,INSERT,UPDATE,DELETE ON project_grants TO memora_access")
    for table in ("workspace_requests", "audit", "project_grants"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    for table, condition in POLICY.items():
        check = {
            "projects": f"org={ORG} AND id={PROJECT}",
            "org_members": f"org={ORG}",
            "orgs": f"id={ORG}",
        }.get(table, condition)
        op.execute(f"""CREATE POLICY workspace ON {table} TO memora_access
              USING ({ACTOR} IS NOT NULL AND ({condition}))
              WITH CHECK ({ACTOR} IS NOT NULL AND ({check}))""")
    # A live leadership role must be handed off before account deactivation.
    for table in ("org_members", "project_members"):
        op.execute(
            f"CREATE POLICY leadership ON {table} FOR SELECT TO memora_owner USING (pg_trigger_depth()>0)"
        )
    op.execute("""CREATE FUNCTION guard_leadership() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public AS $$
        BEGIN
          IF OLD.active AND NOT NEW.active AND EXISTS (
            SELECT FROM public.org_members m WHERE m.user_id=OLD.id AND m.active AND
             (m.role='admin' OR EXISTS (SELECT FROM public.project_members p
               WHERE p.member=m.id AND p.active AND p.role='owner'))
          ) THEN
            RAISE EXCEPTION 'Transfer leadership first' USING ERRCODE='P0401';
          END IF;
          RETURN NEW;
        END $$""")
    op.execute("REVOKE ALL ON FUNCTION guard_leadership() FROM PUBLIC")
    op.execute("""CREATE TRIGGER retain_leaders BEFORE UPDATE OF active ON users
        FOR EACH ROW EXECUTE FUNCTION guard_leadership()""")


def downgrade() -> None:
    op.execute("DROP TRIGGER retain_leaders ON users")
    op.execute("DROP FUNCTION guard_leadership()")
    for table in ("org_members", "project_members"):
        op.execute(f"DROP POLICY leadership ON {table}")
    for table in POLICY:
        op.execute(f"DROP POLICY workspace ON {table}")
    op.execute(
        "REVOKE ALL ON orgs,projects,org_members,project_members,users FROM memora_access"
    )
    op.execute("DROP INDEX actor_orgs")
    for table in ("project_grants", "audit", "workspace_requests", "role_permissions"):
        op.drop_table(table)
    for table in ("org_members", "project_members"):
        op.drop_column(table, "role")
