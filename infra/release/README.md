# Phase 17 · Isolated staging

Synthetic data only. Keep the host isolated throughout. No publication, real source credentials, paid inference or external traffic. The staging checklist remains open.

## Prepare

Use approved base digests as bare 64-character hexadecimal values. From repository root build with Docker BuildKit and record the resulting immutable registry references through the approved release process.

```sh
docker build -f infra/release/backend.Dockerfile --build-arg UV_SHA --build-arg PYTHON_SHA backend
docker build -f infra/release/edge.Dockerfile --build-arg NODE_SHA --build-arg NGINX_SHA .
```

Select uv 0.12.5, Python 3.12 slim, Node 22 and Nginx with TLS. Verify build contexts exclude credentials. Scan and review dependencies and licenses. Record previous and candidate BACKEND_REPO, BACKEND_SHA, EDGE_REPO and EDGE_SHA outside Git. Verify the previous image can read revision 0014 in isolation before cutover.

Provision PRIVATE_NETWORK as an internal network with PostgreSQL, matching vector support and separate private Redis instances for limits and durable broker. Restrict egress at the host. Precreate roles and grants per backend/app/core/bootstrap.py. Use distinct migration, app, auth, access and dispatcher URLs as named in compose.yaml. Migration can SET ROLE memora_owner. Keep operator credentials off runtime services. Use a protected environment file and never print expanded Compose configuration.

Set BROWSER_ORIGIN to https://localhost:8443 and supply a random MEMORA_METRICS_TOKEN at least 32 characters long. Give UID 10001 read access to SIGNING_DIR/key.pem (persistent RSA private key at least 2048 bits), TLS_DIR/fullchain.pem and TLS_DIR/key.pem for localhost, and CONTROL_DIR. Only the operator writes CONTROL_DIR. Give the worker exclusive write access to RAW_DIR. Use absolute paths outside the checkout. Run `docker compose config --quiet` from this directory. Test certificate validation, wrong CA rejection, blocked metrics and absence of other published ports.

## Freeze, capture and expand

Before capture and restore confirm that the respective operator accounts can read the system identifier with `SELECT system_identifier FROM pg_control_system()`. Use independently initialized clusters. A physical clone shares the source identifier and fails the restore guard. Keep these privileges separate from runtime accounts.

1. Serialize the release under the host deployment lock. Remove CONTROL_DIR/admit. Confirm /ready and API requests return 503, /live stays healthy internally. Stop Beat and dispatcher, wait for in-flight API requests and stop API. Run `docker compose stop -t 75 worker`. Check exit status, active attempts and durable queue. The job hard limit is 60 seconds and the lease is 90 seconds. A forced stop or active lease blocks promotion until fenced recovery is verified. Freeze all other writers and deletion.
2. From backend on a trusted operator host use matching pg_dump and pg_restore on PATH or set PG_BIN. Set PGHOST, PGPORT, PGDATABASE, PGUSER, protected PGPASSFILE, verified TLS and BACKUP_KEY_FILE pointing to a separate Fernet key. Capture requires complete read access including RLS tables. Run `uv run --frozen python -m app.rehearsal capture ARCHIVE RAW_ROOT` with a fresh archive path on protected storage. Record the encrypted manifest hash, snapshot time, revision and last recoverable commit independently. Reject missing files, errors or stale archives.
3. On a disconnected matching cluster precreate roles, set libpq variables to the restore operator and maintenance database and run `uv run --frozen python -m app.rehearsal restore ARCHIVE NEW_RAW_ROOT`. Verify independent manifest hash first. Record the generated database name. Quarantine any partial database or directory. Check revision, row counts, citations, digests and authorization. Follow docs/operations/recovery-plan.md for session revocation, purge journal, rights checks and job reconciliation. Keep restored copies offline.
4. After verified backup run `docker compose run --rm migrate` once with the candidate digest. For a clean install use a verified empty disposable database with roles provisioned, then seed only synthetic fixtures. Confirm one head at 0014. No downgrade. Test the previous build against the expanded copy.

## Smoke and rollback

For a local TLS regression run `npm.cmd run build` from frontend on Windows. From the repository root in Linux run `bash infra/release/check-edge.sh` as an ordinary user with Nginx, OpenSSL, curl and Python 3. Set MIME_TYPES to the Nginx mime.types file if outside /etc/nginx. The script substitutes temporary filesystem paths and loopback ports 18080 and 18443. It uses a fixture upstream. It checks the built index, readiness and API routing, metrics denial and untrusted certificate rejection. Run the authenticated probe separately on the deployed stack.

Start candidate with `docker compose up -d api worker dispatcher edge` and recreate edge whenever API changes address. While isolated create CONTROL_DIR/admit. Verify a dedicated synthetic S03 account with import rights. Set SMOKE_CA to the trusted CA file, SMOKE_EMAIL, SMOKE_PASSWORD_FILE and UUIDs SMOKE_ORG, SMOKE_PROJECT, SMOKE_SOURCE and SMOKE_KEY. Use a fresh key per rollout and reuse it for retries. From backend run `uv run --frozen python ../infra/release/smoke.py`. Require anonymous denial, authenticated import success, the expected source task and logout. Revoke sessions manually on failed logout. Restart and repeat before resuming Beat.

On failure close admission, drain again, restore previous digests and recreate services against expanded schema. Repeat smoke before resuming. If incompatible stay offline. Use the isolated restore flow for data recovery. Record snapshot-to-failure interval and incident-to-verified-service duration against 24 h RPO and 4 h RTO. Escalate any gap. Keep staging isolated until prerequisite gates and release approval are recorded.
