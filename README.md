# IssueScout

**Find meaningful open-source work. Understand it before you start. Track your contribution.**

IssueScout is a portfolio-grade open-source contribution discovery app. It indexes public GitHub issues, filters opportunities by language and topic, lets contributors save issues, ranks opportunities against a manually maintained skill profile, creates repository-grounded contribution briefs, and tracks pull requests.

## Product status

The first usable product slice is implemented: repository and issue ingestion, searchable issue catalogue, GitHub OAuth, encrypted token storage, user-scoped skills and saved issues, transparent recommendation baseline, documentation chunking and cited briefs, PR tracking, migrations, Docker Compose and CI. The ranking and brief systems deliberately expose their baseline/fallback behaviour rather than pretending an untrained ML model or unavailable LLM exists.

The API and worker now support continuous scheduled synchronisation, public repository discovery, signed GitHub webhook ingestion for installed repositories, idempotent webhook delivery handling, tracked-PR refresh, and a public catalogue freshness endpoint. This is still not a claim that every public GitHub repository is indexed or that the hosted service is live: discovery is rate-limit-aware and bounded, webhooks only cover repositories installed on the GitHub App, and the worker must be deployed and configured. Remaining production work includes learned ranking, vector retrieval, observability, load/E2E evidence and hosted deployment. See [PROGRESS](docs/PROGRESS.md).

## Screens

- Discover: URL-backed text, language and label filters.
- Issue detail: original issue, contribution brief, source links, setup guidance, contribution rules, AI-policy status and open questions.
- Recommendations: skill overlap with human-readable ranking reasons.
- Saved: private, user-scoped bookmarks.
- PR tracker: add and view public GitHub pull requests.
- Admin: sync repositories and documentation, inspect ingestion history.

## Architecture

IssueScout uses a modular monolith. See [architecture](docs/ARCHITECTURE.md) and the [ADRs](docs/adr/).

```mermaid
flowchart LR
  GH[GitHub REST API] --> ING[Ingestion service]
  ING --> DB[(PostgreSQL)]
  DB --> SEARCH[Search and baseline ranking]
  DB --> DOCS[Markdown chunk retrieval]
  DOCS --> BRIEF[Ollama provider or deterministic fallback]
  SEARCH --> API[FastAPI]
  BRIEF --> API
  API <--> WEB[Next.js App Router]
  API --> REDIS[(Redis token bucket)]
  USER[Contributor] --> WEB
```

## Quick start

### Requirements

- Python 3.11+ (tested here with Python 3.13)
- Node.js 22+
- Docker Desktop / Docker Engine and Compose v2 for the full stack
- A GitHub OAuth app only if you want sign-in, saved issues, skills and PR tracking

### Configure

```bash
cp .env.example .env
```

Generate the three required secrets and put them in `.env`:

```bash
python -c 'import secrets; print(secrets.token_urlsafe(48))' # SESSION_SECRET
python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())' # TOKEN_ENCRYPTION_KEY
python -c 'import secrets; print(secrets.token_urlsafe(48))' # ADMIN_API_KEY
```

For GitHub sign-in, create an OAuth App in GitHub Developer Settings:

- Homepage URL: `http://localhost:3000`
- Authorization callback URL: `http://localhost:8000/auth/callback`
- Set `GITHUB_CLIENT_ID` and `GITHUB_CLIENT_SECRET` in `.env`.
- Only `read:user` is requested. IssueScout does not request repository write permissions.

For continuous catalogue updates, set `GITHUB_TOKEN` to a fine-grained token with public repository metadata/issues read access (or replace the static token with a GitHub App installation-token provider before scaling production ingestion). The worker polls indexed repositories every 15 minutes by default and discovers additional public repositories every 6 hours using `GITHUB_DISCOVERY_QUERIES`. Adjust intervals to respect GitHub rate limits.

For near-real-time updates to repositories where the GitHub App is installed, configure a GitHub App webhook pointing to `https://YOUR_HOST/api/v1/webhooks/github`, subscribe to `issues`, `issue_comment` and `pull_request`, set a strong `GITHUB_WEBHOOK_SECRET`, and make the endpoint publicly reachable over HTTPS. Webhooks are HMAC-SHA256 verified and delivery IDs are deduplicated. Public GitHub webhooks are not a global firehose: the App only receives events for repositories where it is installed.

### Start the application

```bash
docker compose up --build
```

Open <http://localhost:3000>. API documentation is at <http://localhost:8000/docs>.

Compose starts PostgreSQL, Redis, the FastAPI service (runs Alembic migrations before startup), the continuous GitHub worker and the Next.js development server. For a local backend-only setup, install `requirements.lock`, set `PYTHONPATH=apps/api`, run `alembic upgrade head`, then run `uvicorn app.main:app --reload`.

### Ingest the seed repositories

The starter catalogue is in `repositories.json`. Ingest each repository and its docs with the admin key:

```bash
curl -X POST http://localhost:8000/api/v1/admin/repos/pallets/flask/sync \
  -H "X-Admin-Key: $ADMIN_API_KEY"
curl -X POST http://localhost:8000/api/v1/admin/repos/pallets/flask/documents/sync \
  -H "X-Admin-Key: $ADMIN_API_KEY"
```

Repeat for `psf/requests` and `fastapi/fastapi`. `GITHUB_TOKEN` is optional for public repositories but recommended to increase API quota. Keep it in `.env`; never commit it.

### Optional local LLM

Set `OLLAMA_BASE_URL` and `OLLAMA_MODEL` in `.env`, start Ollama locally and pull a model that fits your machine. IssueScout uses it only for brief summary and expected-change text. If it is unavailable or returns invalid JSON, the deterministic fallback remains available. Retrieved repository content is treated as untrusted data and the model receives no tools.

## Development commands

```bash
# API
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.lock
PYTHONPATH=apps/api alembic upgrade head
PYTHONPATH=apps/api uvicorn app.main:app --reload

# Frontend
cd apps/web
npm install
npm run dev
npm run typecheck
npm run build

# Tests and quality
cd ../..
PYTHONPATH=apps/api pytest -q
ruff check apps/api tests
```

## API surface

| Area | Endpoints |
|---|---|
| Health | `GET /health`, `GET /ready` |
| Auth | `GET /auth/github`, `GET /auth/callback`, `POST /auth/logout` |
| Profile | `GET /api/v1/me`, `PUT /api/v1/me/skills`, `DELETE /api/v1/me` |
| Issues | `GET /api/v1/issues`, `GET /api/v1/issues/{id}` |
| Recommendations | `GET /api/v1/recommendations` |
| Briefs | `POST /api/v1/issues/{id}/brief` |
| Saved | `GET /api/v1/saved`, `POST/DELETE /api/v1/issues/{id}/save` |
| PR tracker | `GET/POST /api/v1/tracked-prs`, `DELETE /api/v1/tracked-prs/{id}` |
| Admin | `POST /api/v1/admin/repos/{owner}/{name}/sync`, `POST /api/v1/admin/repos/{owner}/{name}/documents/sync`, `POST /api/v1/admin/discover`, `GET /api/v1/admin/ingestion-runs` |
| GitHub sync | `POST /api/v1/webhooks/github`, `GET /api/v1/sync-status` |

## Design system

The interface uses a restrained shadcn/Radix-inspired visual system with Lucide icons, [Libraries.dev Border Beam](https://libraries.dev/beam) (decorative search-panel accent) and [Thinking Orbs](https://libraries.dev/orbs) (brief-generation/loading states). Motion uses the free patterns in [Transitions.dev](https://transitions.dev/library): card lift, staggered list entrance, toast entrance, shimmer skeletons, focus transitions and reduced-motion fallbacks. The npm libraries are MIT-licensed; no Pro-only transition is used.

## Security notes

- OAuth requests only `read:user`; no repository write scope.
- GitHub tokens are encrypted with Fernet before database storage.
- Session cookies are HttpOnly via Starlette SessionMiddleware, SameSite=Lax, and Secure can be enabled with `COOKIE_SECURE=true` behind HTTPS.
- Mutating user routes require a session-bound CSRF token.
- Saved issues, skills and tracked PRs are scoped to the authenticated user.
- Admin ingestion requires `X-Admin-Key`; it is disabled when `ADMIN_API_KEY` is unset.
- Redis token bucket is atomic via Lua. The in-memory fallback is for local development only; production fails closed if Redis is unavailable.
- Do not expose the development Compose configuration directly to the public internet. Configure HTTPS, strong secrets, secure cookies, managed backups, and production CORS first.

See [threat model](docs/THREAT_MODEL.md) and [runbook](RUNBOOK.md).

## License

MIT. See [LICENSE](LICENSE).

To ingest every configured seed repository in one go after startup:

```bash
export ADMIN_API_KEY="$(grep '^ADMIN_API_KEY=' .env | cut -d= -f2-)"
python scripts/ingest_seed.py
```
