# Project progress

Updated: 2026-12-28

## Implemented in this build

- [x] FastAPI modular monolith and SQLAlchemy data model.
- [x] Initial Alembic migration.
- [x] Health and readiness endpoints.
- [x] GitHub repository metadata and issue ingestion; bounded pagination, ETag handling, retry/backoff and pull-request exclusion.
- [x] Separate long-running worker for scheduled repository synchronisation, configurable GitHub repository discovery and periodic tracked-PR refresh.
- [x] Signed GitHub webhook endpoint with HMAC-SHA256 verification, payload size limit, delivery deduplication, issue lifecycle updates and tracked-PR status updates.
- [x] Public catalogue sync-status endpoint with indexed repository count, last successful sync and failed-run count.
- [x] Docker Compose worker service and documented GitHub webhook configuration.
- [x] Search by text, language, label and owner with offset pagination.
- [x] GitHub OAuth flow with state validation and minimum `read:user` scope.
- [x] Fernet encryption for stored OAuth access tokens.
- [x] Session-bound CSRF protection on mutating user endpoints.
- [x] User-owned skills, saved issues, persisted interactions and tracked PRs.
- [x] Transparent deterministic recommendation baseline with reasons.
- [x] Repository documentation discovery and Markdown heading chunking with content hashes.
- [x] Same-repository lexical retrieval, cached contribution brief and optional Ollama provider with deterministic fallback.
- [x] Atomic Redis Lua token bucket; local development fallback only.
- [x] Responsive discovery, saved, recommendations and PR tracker views; issue detail, cited contribution brief and admin ingestion console.
- [x] Libraries.dev Border Beam and Thinking Orbs components; Transitions.dev-inspired motion tokens, skeletons, toasts and reduced-motion behaviour.
- [x] Keyboard focus, mobile navigation, loading/empty/error states and reduced-motion handling.
- [x] Docker Compose services for PostgreSQL, Redis, API and web.
- [x] CI workflow, security policy, threat model, runbook and ADRs.

## Verification evidence from this environment

- `PYTHONPATH=apps/api pytest -q`: **21 passed** (including webhook signature/deduplication, repository discovery and tracked-PR refresh tests).
- `python -m compileall -q apps/api tests`: passed.
- `DATABASE_URL=sqlite:////tmp/issuescout-migrate.db PYTHONPATH=apps/api python -m alembic upgrade head`: passed.
- `alembic current`: `6fa860660ad9 (head)`.
- `ruff` was not available and package installation was blocked by DNS/network failure; lint has not been verified here.
- Frontend dependency installation timed out; direct `tsc` was attempted but dependencies/types were absent, so Next.js typecheck/build and browser interaction tests have not been verified here.
- `package-lock.json` could not be generated because npm registry access was unavailable; direct frontend dependencies are exact-pinned in `package.json`, but transitive dependency reproducibility still needs a generated lockfile.
- Docker is not installed in this runtime; Compose startup and PostgreSQL/Redis integration have not been verified here.
- Live GitHub ingestion/OAuth, real GitHub webhook delivery and Ollama generation require external credentials/services and were not exercised.
- Frontend changes are present, but frontend typecheck/build and browser tests remain unverified because npm dependencies are not installed in this environment.
- Docker Compose worker/database integration remains unverified because Docker is not installed in this environment.

## Not yet implemented / not claimed complete

- Vector embeddings, pgvector, reciprocal-rank fusion and vector-only baseline.
- Durable distributed job queue (the current worker is a single polling process; deploy one worker replica unless a distributed scheduler/lease is added).
- 300 hand-labelled profile/issue pairs, repository-held-out LightGBM ranking, MLflow tracking and ranking metrics.
- Automated 30-issue brief evaluation and citation correctness regression gate.
- Interaction event persistence beyond current save/dismiss actions.
- Full metrics endpoint, OpenTelemetry, Prometheus/Grafana dashboards and k6 results.
- CodeQL, Dependabot, secret scanning configuration and full pre-commit suite.
- Playwright end-to-end suite and 80% core backend coverage target.
- Public deployment, live demo URL, backup/restore rehearsal and production acceptance.

## Next actions

1. Run `docker compose up --build` on a machine with Docker and working network access.
2. Configure GitHub OAuth app and GitHub App webhook secret; verify login/logout and cross-user isolation with two accounts.
3. Start the worker, ingest the seed repositories, verify scheduled sync and signed webhook delivery using a real GitHub App installation.
4. Run frontend typecheck/build and fix any environment-specific errors.
5. Add testcontainers integration tests and Playwright end-to-end flow.
6. Only then proceed to embeddings/ranking and deployment milestones.
