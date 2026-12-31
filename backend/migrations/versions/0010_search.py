"""Scoped offline search generations."""

from alembic import op
from sqlalchemy import text

revision = "0010"
down_revision = "0009"


def upgrade() -> None:
    native = op.get_bind().scalar(
        text("SELECT EXISTS(SELECT FROM pg_extension WHERE extname='vector')")
    )
    embedding = "vector(384)" if native else "real[]"
    check = (
        "vector_dims(embedding)=384"
        if native
        else "array_ndims(embedding)=1 AND cardinality(embedding)=384"
    )
    for name, columns in {
        "search_generations": """manifest text NOT NULL,created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        UNIQUE(org,project,id,manifest)""",
        "search_heads": """generation uuid NOT NULL,UNIQUE(org,project),
        FOREIGN KEY(org,project,generation) REFERENCES search_generations(org,project,id)""",
        "chunks": """generation uuid NOT NULL,revision uuid NOT NULL,ordinal integer NOT NULL,
        start_pos integer NOT NULL,stop_pos integer NOT NULL,body text NOT NULL,issue text,features text[] NOT NULL,
        lexical tsvector GENERATED ALWAYS AS (to_tsvector('simple'::regconfig,body)) STORED,
        CHECK(start_pos>=0 AND stop_pos=start_pos+char_length(body) AND stop_pos>start_pos),
        UNIQUE(generation,revision,ordinal),UNIQUE(org,project,generation,id),
        FOREIGN KEY(org,project,generation) REFERENCES search_generations(org,project,id),
        FOREIGN KEY(org,project,revision) REFERENCES revisions(org,project,id)""",
        "embeddings": f"""generation uuid NOT NULL,chunk uuid NOT NULL UNIQUE,manifest text NOT NULL,
        embedding {embedding} NOT NULL CHECK({check}),
        FOREIGN KEY(org,project,generation,chunk) REFERENCES chunks(org,project,generation,id),
        FOREIGN KEY(org,project,generation,manifest) REFERENCES search_generations(org,project,id,manifest)""",
    }.items():
        op.execute(f"""CREATE TABLE {name}(id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        org uuid NOT NULL,project uuid NOT NULL,UNIQUE(org,project,id),
        FOREIGN KEY(org,project) REFERENCES projects(org,id),{columns})""")
        op.execute(f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {name} FORCE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY scoped ON {name} TO memora_access USING(
        org=nullif(current_setting('memora.org',true),'')::uuid
        AND project=nullif(current_setting('memora.project',true),'')::uuid
        AND nullif(current_setting('memora.actor',true),'') IS NOT NULL)""")
        op.execute(f"GRANT SELECT,INSERT ON {name} TO memora_access")
    op.execute("GRANT UPDATE(generation) ON search_heads TO memora_access")
    op.execute("CREATE INDEX chunks_lexical ON chunks USING gin(lexical)")
    op.execute("CREATE INDEX chunks_issue ON chunks(org,project,generation,issue)")
    op.execute("CREATE INDEX chunks_revision ON chunks(revision)")
    op.execute("CREATE INDEX embedding_generation ON embeddings(generation)")
    if native:
        op.execute("""CREATE FUNCTION search_cosine(a vector,b real[]) RETURNS float8 LANGUAGE sql IMMUTABLE STRICT
        AS $$ SELECT 1-(a <=> b::vector) $$""")
    else:
        op.execute("""CREATE FUNCTION search_cosine(a real[],b real[]) RETURNS float8 LANGUAGE sql IMMUTABLE STRICT
        AS $$ SELECT sum(x*y)/nullif(sqrt(sum(x*x)*sum(y*y)),0) FROM unnest(a,b) v(x,y) $$""")


def downgrade() -> None:
    op.execute("DROP FUNCTION search_cosine")
    for name in ("embeddings", "chunks", "search_heads", "search_generations"):
        op.drop_table(name)
