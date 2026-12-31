# Engineering agreement

Read PROJECT_STATUS.md, docs/README.md, the approved phase, linked contracts and ADRs before work. Wait for owner approval before Phase 1. Respect the authorized phase and preserve user changes. Never report passing checks without command and result evidence.

- Keep domain logic in feature services shared by FastAPI and Celery. Use typed contracts, explicit transactions, Alembic revisions and pinned dependencies. Record architectural changes as ADRs.
- Start deterministic changes with a failing test. Cover denial, tenant boundaries, retry and concurrent writes. Check Ruff, mypy, Pytest, TypeScript, Vitest, build and relevant Playwright journeys once configured.
- Never use live source credentials in simulation or paid inference in default tests. Keep secrets, personal data and raw prompts out of source control and logs.
- Bind scope server-side, recheck every derivative and audit sensitive actions. Preserve provenance and corrections. No autonomous source actions.
- Update traceability, API contracts, operating notes and phase evidence together. Keep incomplete gates open.
