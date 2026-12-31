# Memora · ContextBridge

Phase 17 local rehearsal implemented. Staging exit gate FAIL. P15-T004, P16-T004, staging and release approval remain open. Phase 18 unstarted.

## Cross-phase follow-up

- With PostgreSQL 18, broker tests enabled and Chrome, `uv run --frozen python -m pytest --import-mode=importlib ../tests -q --tb=short --show-capture=no` passed 117 tests in 217.36 s before the scoring change. Frontend `npm.cmd test` passed 12 tests and `npm.cmd run build` passed TypeScript and Vite. `uv pip check` found compatible packages.
- P10 native follow-up used a disposable WSL PostgreSQL 16.16 cluster with Ubuntu pgvector 0.6.0. Provisioned roles, applied 0001, seeded users, upgraded to head, asserted vector(384) storage and ran tests.search.test_evaluation.test_rankings against memora_access. Both generations returned recall 0.9675, MRR 0.990625 and nDCG 0.971536. All 20 empty cases and the deletion and disconnect assertions passed. This is a provisional synthetic test. Target pgvector 0.8.x remains unverified.
- P15-T004 originally treated zero observations as balanced. The added counterbalance regression failed first. After the scoring correction, `python -m pytest ../tests/assurance/test_contract.py -q` passed three tests. No human results or independent review were available.
- P16-T004 originally missed unknown provider usage. The new promtool test failed on the absent alert. With the rule added, `python3 infra/monitoring/check_delivery.py` passed configuration validation using temporary authorization files, eight rules and alert tests. Prometheus 2.45.3 and Alertmanager 0.26.0 sent firing and resolved events to a disposable local receiver. The approved staging path still needs verification.
- No approved staging target, previous release image references or trial and review evidence are available. Docker and Podman remain unavailable. Fresh Compose startup and persistence, hosted CI, image rollback, end-to-end staging recovery and platform approvals remain outstanding. Do not promote or enable external connectors.

## Phase 17 evidence / uncommitted working tree

See [runbook](infra/release/README.md) and [ADR 28](docs/adr/028-rehearsal.md). No schema change. Removing the admission marker originally returned 200 in the new failing test. The guarded API now returns 503 and recovers after marker recreation.

From backend with PG_BIN set to PostgreSQL 18, RUN_BROKER_TESTS=1 and CHROME_CHANNEL=chrome, `uv run --frozen python -m pytest --import-mode=importlib ../tests -q --tb=short --show-capture=no` passed 112 tests in 297.53 s on the initial suite. The subsequent focused run of ../tests/release with -s passed two tests including the strengthened 0013 to 0014 expansion. The separate ../tests/release/test_smoke.py run passed four HTTP mock tests. The disposable restore took 2.890 s and excluded a synthetic commit made 0.547 s after capture finished. This interval excludes backup time and gives no staging RPO guarantee.

`uv run --frozen ruff check app migrations simulation ../tests ../infra/release` passed. `uv run --frozen mypy app migrations simulation ../infra/release/smoke.py` passed 77 files. `uv pip check` reported compatible packages. Frontend `npm.cmd test` passed 12 tests and `npm.cmd run build` passed TypeScript and Vite. Python YAML assertions checked the sole published edge port, shared backend image, nonroot users and read-only roots.

### Phase 17 follow-up

From backend with PostgreSQL 18, RUN_BROKER_TESTS=1 and CHROME_CHANNEL=chrome, `uv run --frozen python -m pytest --import-mode=importlib ../tests/release ../tests/jobs ../tests/auth/test_browser.py -q -s --tb=short --show-capture=no` passed 12 tests in 108.96 s. The Ruff, mypy and package compatibility commands above passed again. The full historical suite was not repeated in this follow-up.

The new same-cluster test initially failed because restore accepted the source PostgreSQL instance. The encrypted manifest now records the system identifier. A second disposable cluster restored revision 0013 and verified the artifact in 2.172 s while the source stayed at 0014. A synthetic commit 0.235 s after capture was absent as expected. The same-cluster guard fails before creating restore output.

In Ubuntu WSL, `bash infra/release/check-edge.sh` initially exposed a nonroot permission error opening /dev/stderr. After switching to the Nginx stderr setting, Nginx 1.24.0 with the packaged MIME types passed config validation, TLS trust and rejection, built index comparison, fixture API and readiness routing and private metrics denial. The workflow includes this check. Hosted CI remains unverified.

The authenticated S03 probe ran through FastAPI TestClient, disposable PostgreSQL, Redis and a real Celery solo worker. A second task paused after claim. Closing admission returned 503 on a new request, the task finished after the shutdown request and the worker exited cleanly in 1.547 s. This does not exercise container SIGTERM or prefork workers.

No Docker or Podman runtime on Windows or WSL. No staging deployment or previous release digest was available. Image builds, integrated staging TLS, deployment drain, prior-image compatibility and end-to-end staging recovery remain unverified. No pilot.

## Phase 16 evidence / uncommitted working tree

See [operations](infra/monitoring/README.md), [monitoring measurements](docs/operations/monitoring-plan.md) and [ADR 27](docs/adr/027-telemetry.md). Revision 0014 adds nullable outbox and attempt span contexts. The first timeout test failed because the provider emitted no safe code. Redaction checks now cover that failure and unbounded stage names. An initial constraint rejected SDK flags 03. The corrected version accepts flags 00 through 03. Tested real Redis/Celery delivery and repair, scoped dashboard and trace denials, exact held reservation, overdue alerts, worker drain and Chrome cancellation recovery.

From backend with PostgreSQL 18, PG_BIN, CHROME_CHANNEL=chrome and RUN_BROKER_TESTS=1, `uv run --frozen python -m pytest --import-mode=importlib ../tests -q --tb=short --show-capture=no -s` passed 110 tests in 243.69 seconds. After adding queued-age monitoring and 50 benchmark jobs, the selection `-k "ten_readers or test_operations or test_extraction or telemetry or browser_session"` passed six with a Redis startup timeout for Chrome. Rerunning `uv run --frozen python -m pytest --import-mode=importlib ../tests/auth/test_browser.py ../tests/assurance/test_drills.py -q --tb=short --show-capture=no -s -k "browser_session or ten_readers"` passed both in 123.38 seconds. Final `uv run --frozen ruff check app migrations simulation ../tests --output-format concise` passed, `uv run --frozen mypy app migrations simulation` passed 75 files and `uv pip check` reported 100 compatible packages. Frontend `npm.cmd test` passed 12 tests and `npm.cmd run build` passed TypeScript and Vite.

The monitoring YAML and eight-panel JSON were parsed with PyYAML and Python json. Docker and promtool were unavailable. No external notification was sent. Full staging provisioning and alert delivery, worker heartbeat, native pgvector, independent review, onboarding trials and earlier release checks remain open. The Phase 15 environment manifest identifies the prior run, before the new dependencies and schema.

## Phase 15 evidence / uncommitted working tree

See [release scorecard](docs/testing/phase-15-scorecard.md) and [run manifest](tests/evals/environment-v1.json). No application code changed. The first unauthorized citation test failed on the missing scorer. The 100-question archive was frozen before measurement. The graph scored 6/20 under the initial exact rule and 20/20 for factual completeness. The scorecard retains both results and explains the separate caution check introduced after the first run. The fixed baseline lacked the second fact in 20/20 dependency cases.

From backend on Windows with PostgreSQL 18, PG_BIN, RUN_BROKER_TESTS=1 and CHROME_CHANNEL=chrome, `uv run --frozen python -m pytest --import-mode=importlib ../tests -q --tb=short --show-capture=no -s` passed 106 tests in 207.40s. An earlier full run had 105 passes and one Redis timeout at browser setup. The isolated browser rerun passed in 61.22s before the clean full run. `uv run --frozen ruff check app migrations simulation ../tests --output-format concise` passed. `uv run --frozen mypy app migrations simulation` passed 72 files. `uv pip check` found 98 compatible packages. Frontend `npm.cmd ls --depth=0` listed installed dependencies, `npm.cmd test` passed 12 tests and `npm.cmd run build` passed TypeScript and Vite.

Clean rerun p95 was 228.1 ms for synthetic retrieval and 138.8 ms for a subsequent fixed lookup. Restore with one artifact and finalization recovery took 3.566 seconds. These results use local array storage. Native pgvector, Compose, scheduled backups and recovery, clean-checkout CI, dependency advisory clearance, independent quality review and consenting participant comparisons remain unverified. No paid inference or human measurements were performed.

## Phase 14 evidence · uncommitted working tree

See [workspace operations](docs/operations/phase-14-workspace.md) and [ADR 26](docs/adr/026-workspace-overview.md). The first stale-response test failed to collect because the scope module was missing. The final suite covers abort and late completion, permission-based navigation, loss of access, offline clearing, reauthorization and unsent Ask input across epoch changes. The selected project card uses scoped counts, current source clocks and evidence links.

From backend with PG_BIN, RUN_BROKER_TESTS=1 and CHROME_CHANNEL=chrome, `uv run --frozen python -m pytest --import-mode=importlib ../tests -q --tb=short --show-capture=no` passed 99 tests in 131.24 seconds. `uv run --frozen ruff check app migrations simulation ../tests --output-format concise` passed. `uv run --frozen mypy app migrations simulation` passed for 72 files. Frontend `npm.cmd test` passed 12 tests in 6 files. `npm.cmd run build` passed TypeScript and Vite.

Chrome exercised organization home, project workspace, responsibilities, transition creation, handover review and Ask at 360 and 1280 pixels. Checks sampled keyboard order, focus outlines, dialog focus return and horizontal overflow. A full accessibility audit, real devices and large project performance remain unverified. The local simulation flags source clocks older than 24 hours. The current client uses the existing typed fetch and page routing conventions.

## Phase 13 evidence · uncommitted working tree

See [transfer operations](docs/operations/phase-13-transfers.md) and [ADR 25](docs/adr/025-reviewed-transfers.md). The changed-audience test first failed to collect because app.handover did not exist. Integration tests caught roster serialization and an incomplete fixture sync. The final mapped fixture syncs S04, inserts a verified simulation mapping, then syncs again. Checked temporary and permanent release, an unknown recipient, three-task selection, source coverage drift, a narrower recipient projection, concurrent edits, exact approval sequence, escaped download, revoked export, worker rollback and duplicate delivery.

From backend with PG_BIN, RUN_BROKER_TESTS=1 and CHROME_CHANNEL=chrome, `uv run --frozen python -m pytest --import-mode=importlib ../tests -q --tb=short --show-capture=no` passed 99 tests in 128.19 seconds. The final empty-body export change was checked separately with `-k "handover or changed_audience" -x` (3 passed, 96 deselected). `uv run --frozen ruff check app migrations simulation ../tests --output-format concise` passed. `uv run --frozen mypy app migrations simulation` passed for 71 source files. Frontend `npm.cmd test` passed 8 tests. `npm.cmd run build` passed TypeScript and Vite.

Chrome exercised preview, generation, review, edit, approval and withholding publication without a recipient. Publication and recipient access were verified with the API and frontend component tests. A two-session browser transfer remains unverified. Owners manage transfers. Only existing active owners and members with task access can participate. No automatic grants or live inference. Section assembly is synchronous inside one fenced worker transaction. Test larger project sizes before expanding beyond simulation.

## Phase 12 evidence · uncommitted working tree

See [operations](docs/operations/phase-12-investigation.md), [ADR 24](docs/adr/024-investigation.md) and [paired comparison](docs/testing/ai-evaluation.md). The initial expired-checkpoint test failed to collect before the module existed. The final tests exercise strict tool inputs, fixed routing, forced chains, repeated targets, expiry, one transient retry, policy changes and Chrome /ask with broker dispatch. A synthetic four-step chain stopped without releasing partial claims. The paired S04 trial gained three complete answers across three repetitions of one question at 83.16 ms added per answer.

Backend with PG_BIN, CHROME_CHANNEL=chrome and RUN_BROKER_TESTS=1 ran `uv run --frozen python -m pytest --import-mode=importlib ../tests -q --tb=short` with 96 passed in 119.66s. After adding the interrupted-save assertion, the same command with `-k "test_assistant or investigation" -x` passed 4 with 92 deselected. `uv run --frozen ruff check app migrations simulation ../tests --output-format concise` passed and `uv run --frozen mypy app migrations simulation` passed for 66 files. `uv pip check` found 98 compatible packages. Frontend `npm.cmd test` passed 6 tests and `npm.cmd run build` passed TypeScript and Vite. No paid model calls. The deadline is cooperative and repeated projection reads still need scale testing.

## Phase 11 evidence · uncommitted working tree

See [assistant operations](docs/operations/phase-11-assistant.md) and [ADR 23](docs/adr/023-evidence-assistant.md). From backend with PG_BIN, CHROME_CHANNEL=chrome and RUN_BROKER_TESTS=1, `uv run --frozen python -m pytest --import-mode=importlib ../tests -q --tb=short` passed 93 tests with one Starlette HTTPX deprecation warning. `uv run --frozen ruff check app migrations simulation ../tests --output-format concise` passed. `uv run --frozen mypy app migrations simulation` passed for 62 files. Frontend `npm.cmd test` passed 6 tests. `npm.cmd run build` passed TypeScript and Vite.

The unsupported-resolution test initially failed to collect because the module was absent. Verified private actor boundaries, worker retries, concurrent turn admission, status and count projections, as-of answers, ambiguity, conflicting evidence, why-then-when, unsupported closure and revoked history. Chrome initially failed to locate dynamically rendered evidence with :target. The final test checks the linked assertion ID, visible quotation and explicit location marker, then confirms that disconnecting Jira hides the dependent turns. The local extractive assistant uses no external model or paid calls. The checks cover synthetic questions and do not establish broad natural-language accuracy.

## Phase 10 evidence · uncommitted working tree

See [search operations](docs/operations/phase-10-search.md) and [ADR 22](docs/adr/022-offline-search.md). On Windows with PostgreSQL 18, PG_BIN, CHROME_CHANNEL=chrome, RUN_BROKER_TESTS=1, disposable Redis and Celery solo, `uv run --frozen python -m pytest --import-mode=importlib ../tests -q --tb=short -s` passed 90 tests with one Starlette HTTPX deprecation warning. `uv run --frozen ruff check app migrations simulation ../tests --output-format concise` passed. `uv run --frozen mypy app migrations simulation` passed for 57 files. `uv pip check` found 74 compatible packages. Frontend `npm.cmd test` passed 6 tests. `npm.cmd run build` passed TypeScript and Vite.

The retired-vector contract failed to collect before implementation. Chrome verified project search, comparison and activation. Database checks covered historical retrieval, a missing index, rollback, stale switch refusal and zero hits after revocation. Both generations reached provisional recall@5 and precision@5 of 0.965 on 80 labeled queries, with 20 of 20 missing-topic searches empty. See [evaluation details](docs/testing/ai-evaluation.md). Native PostgreSQL used the checked array fallback because pgvector was unavailable. The local encoder uses a pinned synthetic term-document corpus. No inference service was contacted.

## Phase 09 evidence · uncommitted working tree

See [timeline operations](docs/operations/phase-09-knowledge.md) and [ADR 21](docs/adr/021-temporal-index.md). From backend with PG_BIN, CHROME_CHANNEL=chrome and RUN_BROKER_TESTS=1 on Windows, PostgreSQL 18, disposable Redis and Celery solo, `uv run --frozen python -m pytest --import-mode=importlib ../tests -q --tb=short -x` passed 86 tests with one Starlette HTTPX deprecation warning. `uv run --frozen ruff check app migrations simulation ../tests --output-format concise` passed. `uv run --frozen mypy app migrations simulation` passed for 51 files. Frontend `npm.cmd test` passed 6 tests. `npm.cmd run build` passed TypeScript and Vite.

The first unverified-owner test failed at collection before implementation. Verified all six permutations of a three-event history, half-open intervals, effective and recorded snapshots, linked discussions, equal-time disagreement, verified member filtering, denied evidence, one successful concurrent correction with a stale 409, retention of original evidence and suppression after disconnect. Chrome visited timeline, responsibilities, freshness and assigned reviews. S08 and S09 now use complete single-page versions of their original deliveries. Provider IDs remain unchanged. Pending transcripts stop without successful freshness. The index is rebuilt synchronously for bounded fixtures. Existing Phase 08 projects need one sync replay for initial indexing. No live provider or paid inference was used.

## Phase 08 evidence · uncommitted working tree

See [candidate review](docs/operations/phase-08-extraction.md) and [ADR 20](docs/adr/020-bounded-proposals.md). Windows, Chrome, PostgreSQL 18, Celery solo and disposable WSL Redis. With PG_BIN configured, CHROME_CHANNEL=chrome and RUN_BROKER_TESTS=1, `uv run --frozen python -m pytest --import-mode=importlib ../tests -q --tb=short -x` passed 78 tests with one Starlette HTTPX deprecation warning. An earlier run timed out waiting for Jira import. The rerun with status diagnostics passed through registration, import, replay and recorded proposal review after reload. The timeout cause was not confirmed.

`uv run --frozen ruff check app migrations simulation ../tests --output-format concise` passed. `uv run --frozen mypy app migrations simulation` passed for 46 files. Frontend `npm.cmd test` passed 6 tests. `npm.cmd run build` passed TypeScript and Vite.

The invented quote test initially failed to collect because the module was absent. Focused extraction checks passed 4 tests. Verified exact Unicode spans, S06 risk and rationale, a mixed batch with an invalid subject producing no candidates, scoped review denial, zero live budget, synthetic resume, one completion under concurrent delivery and a held charge after simulated timeout. The official SDK was tested offline with a stub. No paid calls, live model quality evaluation or production billing reconciliation were performed. Candidates remain unverified.

## Phase 07 evidence · uncommitted working tree

See [import operations](docs/operations/phase-07-ingestion.md) and [ADR 19](docs/adr/019-simulation-checkpoints.md). On Windows with PostgreSQL 18, Chrome, Celery solo and disposable WSL Redis, RUN_BROKER_TESTS=1 and CHROME_CHANNEL=chrome, the backend command `uv run --frozen python -m pytest --import-mode=importlib ../tests -q --tb=short -x` passed 74 tests with one Starlette HTTPX deprecation warning. The browser journey used real Redis for authentication and a separate broker. Other authentication unit tests use fakeredis. The browser test invoked dispatch directly. Docker was unavailable.

`uv run --frozen ruff check app migrations simulation ../tests --output-format concise` passed. `uv run --frozen mypy app migrations simulation` passed for 39 files. In frontend, `npm.cmd test` passed 6 tests and `npm.cmd run build` passed TypeScript and Vite.

The first S04 regression returned 404 before implementation. S03 then demonstrated registration through worker import and a second full run with stable task identity, count and revision history. S04 confirmed rollback before next-page publication. S07 preserved a newer status. S24 exposed a concurrent publication failure and passed after switching to create-only publication, also covered by a six-thread storage test. S25 advanced fixture deadlines for retry and S26 held failed data. Verified membership links were seeded by the test administrator. This slice supports synthetic full runs only.

## Phase 06 evidence · uncommitted working tree

See [jobs and recovery](docs/operations/phase-06-jobs.md). Windows, PostgreSQL 18, Chrome, Celery solo and disposable Redis 7 under WSL. RUN_BROKER_TESTS=1 with uv run --frozen python -m pytest --import-mode=importlib ../tests passed 63 tests with one Starlette HTTPX deprecation warning. Ruff and mypy passed. npm test passed 6 tests and npm run build passed.

Verified worker termination on both sides of the effect commit, empty broker replacement, duplicate publication, stale fencing, cancellation, scoped status and browser reload. The process drill invoked repair directly and advanced fixture timestamps. Beat scheduling and the full Compose topology remain unverified. Authentication tests still used fakeredis. No source records were imported.

## Phase 05 evidence · uncommitted working tree

See [simulation and replay](docs/operations/phase-05-simulation.md). Windows, PostgreSQL 18, fakeredis, Chrome. From backend, uv run --frozen python -m pytest --import-mode=importlib ../tests passed 58 tests with one Starlette HTTPX deprecation warning. Ruff and mypy passed for app, migrations and simulation. Vitest passed 6 tests and the TypeScript/Vite production build passed.

Two separate runs of uv run --frozen python -m simulation.replay returned identical counts and hashes for all 20 manifests. Each compares direct file and loopback HTTP. S03 produced 16 deliveries spanning Jira, Slack and Meet. Browser coverage includes connection, selection, preview, reload and disconnect. Preview does not ingest records. No live service credentials were used.

## Phase 04 evidence · uncommitted working tree

See [workspace setup](docs/operations/phase-04-workspaces.md). Windows, PostgreSQL 18, fakeredis and Chrome. From backend, uv run --frozen python -m pytest --import-mode=importlib ../tests passed 30 tests with one Starlette HTTPX deprecation warning. Ruff and mypy passed. From frontend, npm test passed 6 tests and npm run build passed.

Verified organization and project creation, browser switching and reload, admin isolation, revoked access with an existing token, role and delegation controls, last leader protection, competing edits, audit, idempotency and migration restore. The local phase exit scenario passed. Docker Compose with PostgreSQL 16, real Redis and hosted CI remain unverified.

## Phase 03 evidence · uncommitted working tree

See [local authentication](docs/operations/phase-03-auth.md). Windows, PostgreSQL 18, isolated synthetic mailbox and fakeredis. uv sync --locked, Ruff and mypy passed. Pytest passed 25 tests including Playwright Chrome over HTTPS, with one Starlette TestClient HTTPX deprecation warning. Vitest passed 4 tests. TypeScript and Vite production build passed.

Concurrent identical refresh requests returned one success and one denial. Both access tokens were invalid after revocation. Device isolation, logout, one-time redemption, challenge and idle expiry, key retirement, restart recovery and password changes were checked. CI is configured to run the browser journey with Redis. No live Redis, Docker or GitHub Actions result is claimed.

## Phase 02 evidence · uncommitted working tree

See [database runbook](docs/operations/phase-02-database.md). On Windows with PostgreSQL 18, uv sync --locked succeeded. The backend pytest suite passed 14 tests with one Starlette HTTPX deprecation warning. Ruff and mypy passed for the backend and migrations. Frontend npm test passed 2 tests and npm run build passed.

The restored database rejected a foreign project with SQLSTATE 23503. An unscoped checkout on the same backend PID saw zero projects. Concurrent actor scopes, revoked membership, forced owner isolation, rollback and application read-only permissions passed. The test uses a repeated PAY name as a synthetic key. Actual integration keys remain deferred. PostgreSQL 16 Compose startup and remote CI remain unverified.

## Phase 01 evidence · uncommitted working tree

- P01-T001 and T003 implemented. Clean temporary copy of source and locks on Windows with Python 3.12 and Node 22.14. Backend uv sync --locked, uv run --frozen python -m pytest ../tests/platform (4 passed, one Starlette TestClient HTTPX deprecation warning), Ruff and mypy passed. Frontend npm ci, npm test (2 passed), npm run build including tsc passed. DATABASE_URL canary absent from dist.
- Vite loopback proxy to Uvicorn with isolated PostgreSQL 18 returned the shell and /ready 200, 503 during database stop, /live 200 while stopped and /ready 200 after restart. Services shut down after test.
- P01-T002 and T004 implemented but verification pending. Docker unavailable locally. Require a fresh checkout with PostgreSQL 16 Compose startup, named volume persistence across container recreation and browser status check. CI workflow added but not run on GitHub. No approval inferred for unresolved product policies.

For future gates record commit, commands, results, demo evidence, outstanding risks and owner decision.
