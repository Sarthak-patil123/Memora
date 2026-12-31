from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session


@dataclass(frozen=True)
class Scope:
    org: UUID
    project: UUID
    actor: UUID


def build_engine(url: str, pool_size: int = 4) -> Engine:
    if not 1 <= pool_size <= 16:
        raise ValueError("Pool size must be between 1 and 16")
    return create_engine(
        make_url(url).set(drivername="postgresql+psycopg"),
        pool_size=pool_size,
        max_overflow=0,
        pool_timeout=3,
        pool_pre_ping=True,
        hide_parameters=True,
        connect_args={"connect_timeout": 3, "options": "-c timezone=UTC"},
    )


@contextmanager
def transaction(engine: Engine, scope: Scope) -> Iterator[Session]:
    """One call per use case. Scope comes from trusted server-side resolution."""
    with (
        Session(engine, autobegin=False, close_resets_only=False) as session,
        session.begin(),
    ):
        session.execute(
            text("""
                    SELECT set_config('memora.org', :org, true),
                           set_config('memora.project', :project, true),
                           set_config('memora.actor', :actor, true)
                """),
            {
                "org": str(scope.org),
                "project": str(scope.project),
                "actor": str(scope.actor),
            },
        )
        yield session
