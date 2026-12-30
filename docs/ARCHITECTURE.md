# Architecture

IssueScout is a modular monolith. The API owns business rules and persistence; the web client renders user workflows. A future worker can reuse the service layer without splitting the product into microservices.

```mermaid
flowchart TD
  GH[GitHub REST API] --> ING[GitHub ingestion service]
  ING --> R[(Repositories and issues)]
  ING --> DOC[Document ingestion]
  DOC --> CH[(Documents and Markdown chunks)]
  R --> Q[Search API]
  R --> REC[Transparent skill baseline]
  CH --> RET[Same-repository lexical retrieval]
  RET --> BR[Brief service]
  R --> BR
  BR --> LLM[Optional Ollama / deterministic fallback]
  Q --> API[FastAPI modular monolith]
  REC --> API
  BR --> API
  AUTH[GitHub OAuth] --> API
  API <--> WEB[Next.js App Router]
  API --> PG[(PostgreSQL / SQLite dev)]
  API --> REDIS[(Redis atomic token bucket)]
```

## Boundaries

- `apps/api/app/main.py`: HTTP, auth, dependency wiring and request/response handling.
- `models.py`, `schemas.py`, `db.py`: persistence and API contracts.
- `services/github.py`: idempotent GitHub repository/issue ingestion, ETags, bounded pagination and retry/backoff.
- `services/documents.py`: repository documentation discovery and Markdown heading chunking.
- `services/briefs.py`: same-repository retrieval, brief caching, optional local model, deterministic fallback.
- `core/security.py`: token encryption and CSRF checks.
- `apps/web`: responsive Next.js client and presentation layer.

## Important design choices

1. **Modular monolith:** the product is a single-user/team-sized portfolio app; microservices would add operational burden without a demonstrated need.
2. **Polling:** IssueScout does not administer the indexed repositories and cannot install their webhooks. It polls public GitHub APIs with conditional requests.
3. **Baseline before ML:** recommendations use a transparent skill/label heuristic until a labelled dataset and held-out evaluation exist.
4. **Grounded brief fallback:** only documents from the issue's own repository are retrieved. If evidence is missing, the response says so; it does not invent files or AI policies.
5. **PostgreSQL in Compose, SQLite for local tests:** the ORM and Alembic support both. PostgreSQL is the intended persistent environment.
6. **Redis token bucket:** a Lua script performs the refill/check/decrement atomically. A process-local fallback exists only for development.

## Request flow

Search: browser URL filters → `GET /api/v1/issues` → repository join and filters → ordered page → issue cards.

Save: session cookie + CSRF header → authenticated user → unique `(user_id, issue_id)` row.

Brief: issue → same-repository chunks → lexical overlap ranking → optional Ollama JSON generation → cached brief with source IDs and URLs.

## Data lifecycle

Repository and issue ingestion is idempotent on `(owner, name)` and `(repository_id, number)`. Document ingestion stores a SHA-256 content hash and only re-chunks changed documents. User-owned records cascade on account deletion. Issue and repository records are public catalogue data and are not deleted when a user removes their account.
