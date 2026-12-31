"""Offline PostgreSQL snapshot and isolated restore. Run from a trusted operator host."""

import json
import os
import subprocess
import sys
from hashlib import sha256
from pathlib import Path
from uuid import UUID, uuid4

import psycopg
from cryptography.fernet import Fernet
from psycopg import sql

from app.ingestion.storage import Artifacts


def inventory(db: psycopg.Connection[tuple[object, ...]]) -> dict[str, object]:
    db.execute("SET LOCAL row_security=off")
    revisions = db.execute("SELECT version_num FROM alembic_version").fetchall()
    if len(revisions) != 1:
        raise ValueError("Expected one schema head")
    rows = db.execute(
        "SELECT source,digest,size FROM artifacts ORDER BY source,digest,size"
    )
    return {"revision": revisions[0][0], "files": [[str(s), d, n] for s, d, n in rows]}


def binary(name: str) -> str:
    return str(Path(os.getenv("PG_BIN", "")) / name)


def capture(folder: Path, root: Path, cipher: Fernet) -> None:
    folder.mkdir(mode=0o700)
    with psycopg.connect("") as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        snapshot = db.execute("SELECT pg_export_snapshot(),now()").fetchone()
        assert snapshot
        manifest = inventory(db)
        origin = db.execute(
            "SELECT system_identifier FROM pg_control_system()"
        ).fetchone()
        if not origin:
            raise ValueError("Missing source identity")
        manifest["cluster"] = origin[0]
        manifest["time"] = snapshot[1].isoformat()
        hashes: list[str] = []
        with subprocess.Popen(
            [binary("pg_dump"), "-w", "-Fc", "--snapshot", snapshot[0]],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        ) as proc:
            assert proc.stdout
            while part := proc.stdout.read(2**20):
                (folder / f"db-{len(hashes)}").write_bytes(cipher.encrypt(part))
                hashes.append(sha256(part).hexdigest())
            if proc.wait() or not hashes:
                raise ValueError("Dump failed")
        manifest["parts"] = hashes
        files = manifest["files"]
        assert isinstance(files, list)
        for i, (source, digest, size) in enumerate(files):
            data = Artifacts(root, UUID(source)).get(digest)
            if len(data) != size:
                raise ValueError("Size mismatch")
            (folder / f"raw-{i}").write_bytes(cipher.encrypt(data))
        (folder / "manifest").write_bytes(cipher.encrypt(json.dumps(manifest).encode()))


def restore(folder: Path, root: Path, cipher: Fernet) -> str:
    manifest = json.loads(cipher.decrypt((folder / "manifest").read_bytes()))
    name = "rehearsal_" + uuid4().hex
    with psycopg.connect("", autocommit=True) as admin:
        target = admin.execute(
            "SELECT system_identifier FROM pg_control_system()"
        ).fetchone()
        if not target or target[0] == manifest["cluster"]:
            raise ValueError("Restore requires a separate cluster")
        root.mkdir(mode=0o700)
        admin.execute(
            sql.SQL("CREATE DATABASE {} TEMPLATE template0").format(
                sql.Identifier(name)
            )
        )
    with subprocess.Popen(
        [binary("pg_restore"), "-w", "--single-transaction", "-d", name],
        stdin=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    ) as proc:
        assert proc.stdin
        for i, digest in enumerate(manifest["parts"]):
            data = cipher.decrypt((folder / f"db-{i}").read_bytes())
            if sha256(data).hexdigest() != digest:
                raise ValueError("Digest mismatch")
            proc.stdin.write(data)
        proc.stdin.close()
        if proc.wait():
            raise ValueError("Restore failed")
    with psycopg.connect("", dbname=name) as db:
        for key, value in inventory(db).items():
            if value != manifest[key]:
                raise ValueError("Inventory mismatch")
        if db.execute(
            "SELECT 1 FROM pg_constraint WHERE contype='f' AND NOT convalidated"
        ).fetchone():
            raise ValueError("Unvalidated constraint")
    for i, (source, digest, size) in enumerate(manifest["files"]):
        data = cipher.decrypt((folder / f"raw-{i}").read_bytes())
        if len(data) != size or Artifacts(root, UUID(source)).put(data) != digest:
            raise ValueError("Artifact mismatch")
    return name


if __name__ == "__main__":
    try:
        _, action, archive, artifacts = sys.argv
        for var in ("PGDATABASE", "PGHOST", "PGUSER", "PGPORT"):
            if not os.environ.get(var):
                raise ValueError
        cipher = Fernet(Path(os.environ["BACKUP_KEY_FILE"]).read_bytes().strip())
        if action == "capture":
            capture(Path(archive), Path(artifacts), cipher)
        elif action == "restore":
            print(restore(Path(archive), Path(artifacts), cipher))
        else:
            raise ValueError
    except Exception:  # noqa: BLE001 - never print operator credentials at the CLI boundary
        sys.exit("Rehearsal failed. Quarantine partial output.")
