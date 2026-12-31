"""Global identity operations have a separate role from project reads."""

from alembic import op

revision = "0003"
down_revision = "0002"


def upgrade() -> None:
    op.execute("ALTER TABLE users ADD password_hash text, ADD verified_at timestamptz")
    op.execute(
        "CREATE POLICY identity_access ON users TO memora_auth USING (true) WITH CHECK (true)"
    )
    op.execute("GRANT SELECT, INSERT, UPDATE ON users TO memora_auth")
    op.execute("""CREATE TABLE sessions (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id uuid NOT NULL REFERENCES users,
        created_at timestamptz NOT NULL DEFAULT now(),
        expires timestamptz NOT NULL, idle_until timestamptz NOT NULL,
        revoked timestamptz, device text NOT NULL, nonce text NOT NULL,
        CHECK(idle_until <= expires)
    )""")
    op.execute("CREATE INDEX sessions_user ON sessions(user_id,expires)")
    op.execute("""CREATE TABLE tokens (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        family uuid NOT NULL REFERENCES sessions, digest bytea UNIQUE NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now(),
        parent uuid UNIQUE, used timestamptz, expires timestamptz NOT NULL,
        UNIQUE(family,id), FOREIGN KEY(family,parent) REFERENCES tokens(family,id)
    )""")
    op.execute("CREATE UNIQUE INDEX one_current ON tokens(family) WHERE used IS NULL")
    op.execute("""CREATE TABLE challenges (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id uuid NOT NULL REFERENCES users,
        kind text NOT NULL CHECK(kind IN ('verify','reset')),
        digest bytea NOT NULL UNIQUE, expires timestamptz NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now(), used timestamptz
    )""")
    op.execute("CREATE INDEX challenges_user ON challenges(user_id,kind)")
    op.execute("""CREATE TABLE auth_audit (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id uuid REFERENCES users, action text NOT NULL, outcome text NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now(), trace uuid NOT NULL
    )""")
    op.execute("CREATE INDEX auth_audit_user ON auth_audit(user_id,created_at)")
    op.execute(
        "GRANT SELECT,INSERT,UPDATE ON sessions,tokens,challenges TO memora_auth"
    )
    op.execute("GRANT INSERT ON auth_audit TO memora_auth")


def downgrade() -> None:
    for table in ("tokens", "sessions", "challenges", "auth_audit"):
        op.drop_table(table)
    op.execute("DROP POLICY identity_access ON users")
    op.execute("REVOKE SELECT, INSERT, UPDATE ON users FROM memora_auth")
    op.execute("ALTER TABLE users DROP password_hash, DROP verified_at")
