"""Owner-scoped investigation references and nonrenewable allowances."""

from alembic import op

revision = "0012"
down_revision = "0011"


def upgrade() -> None:
    op.execute("""CREATE TABLE checkpoints(
    job uuid PRIMARY KEY,org uuid NOT NULL,project uuid NOT NULL,actor uuid NOT NULL,
    FOREIGN KEY(org,project,actor,job) REFERENCES jobs(org,project,actor,id),
    started timestamptz NOT NULL DEFAULT statement_timestamp(),
    deadline timestamptz NOT NULL DEFAULT statement_timestamp()+interval '40 seconds',
    CHECK(deadline<=started+interval '40 seconds'),
    step integer NOT NULL DEFAULT 0 CHECK(step BETWEEN 0 AND 4),
    calls integer NOT NULL DEFAULT 0 CHECK(calls BETWEEN 0 AND 6),
    tokens integer NOT NULL CHECK(tokens BETWEEN 0 AND 6000),
    retries integer NOT NULL DEFAULT 0 CHECK(retries BETWEEN 0 AND 1),
    fence bigint NOT NULL DEFAULT 0, pending uuid,
    seen uuid[] NOT NULL DEFAULT '{}', refs uuid[] NOT NULL DEFAULT '{}',
    CHECK(cardinality(seen)<=4 AND cardinality(refs)<=8))""")
    op.execute("ALTER TABLE checkpoints ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE checkpoints FORCE ROW LEVEL SECURITY")
    op.execute("""CREATE POLICY scoped ON checkpoints TO memora_access USING(
    org=nullif(current_setting('memora.org',true),'')::uuid AND project=nullif(current_setting('memora.project',true),'')::uuid
    AND actor=nullif(current_setting('memora.actor',true),'')::uuid)""")
    op.execute("""GRANT SELECT,INSERT,UPDATE(step,calls,tokens,retries,fence,pending,seen,refs)
    ON checkpoints TO memora_access""")


def downgrade() -> None:
    op.drop_table("checkpoints")
