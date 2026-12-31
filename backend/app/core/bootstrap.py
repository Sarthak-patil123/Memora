"""Development provisioning. Run only with the isolated migration credentials."""

import os

import psycopg
from psycopg import sql


def provision(
    url: str,
    password: str,
    auth_password: str,
    access_password: str,
    dispatch_password: str,
) -> None:
    if not dispatch_password or dispatch_password in (
        password,
        auth_password,
        access_password,
        psycopg.conninfo.conninfo_to_dict(url).get("password"),
    ):
        raise ValueError("A distinct dispatcher password is required")
    if not access_password or access_password in (
        password,
        auth_password,
        psycopg.conninfo.conninfo_to_dict(url).get("password"),
    ):
        raise ValueError("A distinct workspace password is required")
    if not auth_password or auth_password in (
        password,
        psycopg.conninfo.conninfo_to_dict(url).get("password"),
    ):
        raise ValueError("A distinct authentication password is required")
    if not password or password == psycopg.conninfo.conninfo_to_dict(url).get(
        "password"
    ):
        raise ValueError("A distinct application password is required")
    with psycopg.connect(url) as db:
        db.execute("SELECT pg_advisory_xact_lock(271002)")
        if not db.execute(
            "SELECT 1 FROM pg_roles WHERE rolname='memora_owner'"
        ).fetchone():
            db.execute("CREATE ROLE memora_owner NOLOGIN")
        if not db.execute(
            "SELECT 1 FROM pg_roles WHERE rolname='memora_app'"
        ).fetchone():
            db.execute(
                sql.SQL("CREATE ROLE memora_app LOGIN PASSWORD {}").format(
                    sql.Literal(password)
                )
            )
        if not db.execute(
            "SELECT 1 FROM pg_roles WHERE rolname='memora_auth'"
        ).fetchone():
            db.execute(
                sql.SQL("CREATE ROLE memora_auth LOGIN PASSWORD {}").format(
                    sql.Literal(auth_password)
                )
            )
        if not db.execute(
            "SELECT 1 FROM pg_roles WHERE rolname='memora_access'"
        ).fetchone():
            db.execute(
                sql.SQL("CREATE ROLE memora_access LOGIN PASSWORD {}").format(
                    sql.Literal(access_password)
                )
            )
        if not db.execute(
            "SELECT 1 FROM pg_roles WHERE rolname='memora_dispatch'"
        ).fetchone():
            db.execute(
                sql.SQL("CREATE ROLE memora_dispatch LOGIN PASSWORD {}").format(
                    sql.Literal(dispatch_password)
                )
            )
        roles = db.execute("""
            SELECT rolname, rolcanlogin FROM pg_roles
            WHERE rolname IN ('memora_owner','memora_app','memora_auth','memora_access','memora_dispatch')
              AND NOT (rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb)
              AND NOT EXISTS (
                SELECT FROM pg_auth_members WHERE member=pg_roles.oid
              )
        """).fetchall()
        if dict(roles) != {
            "memora_owner": False,
            "memora_app": True,
            "memora_auth": True,
            "memora_access": True,
            "memora_dispatch": True,
        }:
            raise RuntimeError("Unexpected database role privileges")
        db.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
        if db.execute(
            "SELECT 1 FROM pg_available_extensions WHERE name='vector'"
        ).fetchone():
            db.execute("CREATE EXTENSION IF NOT EXISTS vector")
        db.execute("GRANT CREATE, USAGE ON SCHEMA public TO memora_owner")
        db.execute(
            "GRANT USAGE ON SCHEMA public TO memora_app, memora_auth, memora_access, memora_dispatch"
        )


if __name__ == "__main__":
    provision(
        os.environ["MIGRATION_DATABASE_URL"],
        os.environ["APP_DB_PASSWORD"],
        os.environ["AUTH_DB_PASSWORD"],
        os.environ["ACCESS_DB_PASSWORD"],
        os.environ["DISPATCH_DB_PASSWORD"],
    )
