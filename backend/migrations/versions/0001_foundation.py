"""Initial identity and tenant keys."""

from alembic import op

revision = "0001"
down_revision = None


def upgrade() -> None:
    common = """
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        created_at timestamptz NOT NULL DEFAULT now(),
        lock_version bigint NOT NULL DEFAULT 0 CHECK (lock_version >= 0)
    """
    op.execute(f"""CREATE TABLE users (
        {common}, email_key text NOT NULL UNIQUE CHECK (btrim(email_key) <> ''),
        active boolean NOT NULL DEFAULT false
    )""")
    op.execute(f"""CREATE TABLE orgs (
        {common}, name text NOT NULL CHECK (btrim(name) <> ''),
        epoch bigint NOT NULL DEFAULT 0 CHECK (epoch >= 0)
    )""")
    op.execute(f"""CREATE TABLE projects (
        {common}, org uuid NOT NULL REFERENCES orgs(id),
        name text NOT NULL CHECK (btrim(name) <> ''),
        description text, refreshed timestamptz,
        epoch bigint NOT NULL DEFAULT 0 CHECK (epoch >= 0),
        UNIQUE(org,id)
    )""")
    op.execute(f"""CREATE TABLE org_members (
        {common}, org uuid NOT NULL REFERENCES orgs(id),
        user_id uuid NOT NULL REFERENCES users(id),
        active boolean NOT NULL DEFAULT false,
        UNIQUE(org,id), UNIQUE(org,user_id)
    )""")
    op.execute(f"""CREATE TABLE project_members (
        {common}, org uuid NOT NULL, project uuid NOT NULL, member uuid NOT NULL,
        active boolean NOT NULL DEFAULT false,
        FOREIGN KEY(org,project) REFERENCES projects(org,id),
        FOREIGN KEY(org,member) REFERENCES org_members(org,id),
        UNIQUE(org,project,id), UNIQUE(org,project,member)
    )""")
    op.execute("CREATE INDEX org_members_user ON org_members(user_id)")
    op.execute("CREATE INDEX project_members_member ON project_members(org,member)")
    op.execute("CREATE INDEX orgs_name ON orgs(name)")
    op.execute("CREATE INDEX projects_name ON projects(org,name)")
    for table, prefix in (
        ("users", ""),
        ("orgs", ""),
        ("projects", "org,"),
        ("org_members", "org,"),
        ("project_members", "org,project,"),
    ):
        op.execute(f"CREATE INDEX {table}_time ON {table}({prefix}created_at,id)")


def downgrade() -> None:
    for table in ("project_members", "org_members", "projects", "orgs", "users"):
        op.drop_table(table)
