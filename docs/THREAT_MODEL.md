# Threat model

## Assets

- GitHub OAuth access tokens and user sessions.
- User skills, saved issues and tracked PR metadata.
- Public repository and issue catalogue.
- Admin ingestion capability and external API quota.

## Trust boundaries

- Browser ↔ API: session cookie, CORS and CSRF.
- API ↔ GitHub: OAuth and public REST API.
- API ↔ database/Redis: private infrastructure credentials.
- Brief service ↔ repository content / local LLM: repository text is untrusted input.

## Threats and controls

| Threat | Control | Residual risk |
|---|---|---|
| OAuth login CSRF | Random state stored in signed session and compared on callback | Session secret must be strong and rotated |
| CSRF on user mutations | Session-bound token required in `X-CSRF-Token` | Deploy same-site HTTPS and strict origin policy |
| Token disclosure at rest | Fernet encryption; key supplied via environment | Key management/rotation is operator responsibility |
| Cross-user data access | All user-owned reads/writes filter by authenticated `user_id`; cascading account deletion | Requires two-account integration test before public deployment |
| Ingestion abuse | Admin key required; endpoint disabled without key; rate limiting on search/brief | Admin key rotation and audit trail still needed |
| GitHub rate-limit exhaustion | ETags, bounded pagination, retry/backoff and optional token | Scheduler and global quota coordination not implemented |
| Prompt injection in docs/issues | Text is treated as untrusted; model has no tools/secrets; same-repo retrieval; deterministic fallback | Model output still needs manual review and formal eval |
| XSS from issue content | React escapes plain text; do not render raw Markdown/HTML | Any future Markdown renderer must sanitize with an allowlist |
| Denial of service | Input bounds, bounded page sizes, Redis token bucket | Add reverse-proxy limits and production metrics |
| Secret leakage | `.env` ignored; no secrets in source or logs | Add secret scanning and rotation procedure |

## Deployment requirements

Before public deployment: set long random secrets, enable `COOKIE_SECURE`, terminate TLS, restrict CORS to the deployed frontend, use managed database/Redis credentials, configure backups, restrict admin network access, and verify account isolation with multiple real OAuth accounts. Do not use the Compose development defaults on the public internet.

## Non-goals

IssueScout never writes code, comments, reviews or pull requests to third-party repositories. GitHub OAuth asks only for `read:user`.
