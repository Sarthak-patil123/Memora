"""Persist W3C ancestry across dispatch and worker restarts."""

from alembic import op

revision = "0014"
down_revision = "0013"


def upgrade() -> None:
    for table in ("outbox", "attempts"):
        op.execute(f"""ALTER TABLE {table} ADD COLUMN traceparent varchar(55)
        CHECK(traceparent ~ '^00-[0-9a-f]{{32}}-[0-9a-f]{{16}}-0[0-3]$')""")


def downgrade() -> None:
    for table in ("outbox", "attempts"):
        op.execute(f"ALTER TABLE {table} DROP COLUMN traceparent")
