import os

from alembic import context
from sqlalchemy import text

from app.core.db import build_engine

engine = build_engine(os.environ["MIGRATION_DATABASE_URL"], pool_size=1)
try:
    with engine.begin() as connection:
        connection.execute(text("SET LOCAL ROLE memora_owner"))
        context.configure(connection=connection, transactional_ddl=True)
        with context.begin_transaction():
            context.run_migrations()
finally:
    engine.dispose()
