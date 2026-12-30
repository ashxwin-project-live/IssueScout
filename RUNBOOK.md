# Operations runbook

## Local startup

1. Confirm Docker Desktop/Engine and Compose v2 are running.
2. Copy `.env.example` to `.env`; generate `SESSION_SECRET`, `TOKEN_ENCRYPTION_KEY`, and `ADMIN_API_KEY` as shown in README.
3. Run `docker compose up --build` and wait for PostgreSQL/Redis health checks.
4. Check `http://localhost:8000/health`, `http://localhost:8000/ready`, and `http://localhost:3000`.
5. Ingest seed repositories using the admin API key.

## Backups

For local PostgreSQL:

```bash
docker compose exec -T db pg_dump -U issuescout issuescout > issuescout-$(date +%F).sql
```

Restore into an empty database:

```bash
cat issuescout-YYYY-MM-DD.sql | docker compose exec -T db psql -U issuescout -d issuescout
```

Back up `.env` secrets separately using an approved secrets manager. Never place OAuth encryption keys in the database backup alone: losing the key makes stored tokens undecryptable. This repository has not yet completed a restore rehearsal.

## Rollback

- Application: redeploy the last known-good image/tag.
- Schema: take a backup before migrations. Alembic downgrade is available for the initial schema, but production data migrations require a reviewed forward-fix/restore plan.
- Secrets: rotate GitHub OAuth client secret, `SESSION_SECRET`, `TOKEN_ENCRYPTION_KEY`, or `ADMIN_API_KEY` if compromised. Rotating the encryption key requires decrypt/re-encrypt migration before discarding the old key.

## Common failures

### API cannot connect to PostgreSQL

- Check `docker compose ps` and `docker compose logs db api`.
- Verify `DATABASE_URL` hostname is `db` inside Compose, credentials match, and health check is green.
- Check migration logs before restarting.

### GitHub ingestion returns 403/502

- Check `GITHUB_TOKEN` and GitHub rate-limit headers.
- Confirm repository owner/name and public visibility.
- Retry after the rate-limit reset. Ingestion retries transient errors but has a bounded retry count and five-page cap per run.

### Sign-in or saved issues fail

- Verify OAuth callback URL exactly matches the GitHub OAuth App.
- Check `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET`, `TOKEN_ENCRYPTION_KEY`, `SESSION_SECRET`, and browser cookie settings.
- For HTTPS deployment set `COOKIE_SECURE=true` and update callback/CORS/frontend URLs.

### Redis unavailable

- Local development can use the process-local fallback. Production fails closed with 503; restore Redis connectivity before reopening traffic.

## Observability gaps

Structured JSON logging, metrics export, tracing and dashboards are not yet implemented. Do not claim SLOs or load-test performance until instrumentation and a measured test run exist.
