"""Add pgvector HNSW cosine index when native vector extension is enabled."""

from alembic import op
from sqlalchemy import text

revision = "0015"
down_revision = "0014"


def upgrade() -> None:
    native = op.get_bind().scalar(
        text("SELECT EXISTS(SELECT FROM pg_extension WHERE extname='vector')")
    )
    if native:
        op.execute(
            "CREATE INDEX IF NOT EXISTS embeddings_hnsw_cosine "
            "ON embeddings USING hnsw (embedding vector_cosine_ops)"
        )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS embeddings_hnsw_cosine")
