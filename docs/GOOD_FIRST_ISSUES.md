# Suggested good-first-issue backlog

These are proposed starter tasks for contributors; they are not published GitHub issues.

1. **Add a language filter test matrix** — cover empty, unknown and case-insensitive language filters. Acceptance: API tests cover each case and assert stable response shape.
2. **Add an issue-card accessibility pass** — verify keyboard focus, link names and contrast at mobile widths. Acceptance: documented manual checks and a Playwright test when the E2E suite lands.
3. **Add cursor pagination** — replace offset pagination with a stable cursor based on `(updated_at, id)`. Acceptance: no duplicate or skipped issue across page boundaries while new issues arrive.
4. **Add a repository ingestion fixture pack** — record GitHub API fixtures for pagination, 304, rate-limit and pull-request exclusion. Acceptance: no live network required in tests.
5. **Add a brief evaluation fixture** — create a small hand-reviewed repository-doc/issue fixture and verify that source IDs are valid and cross-repository chunks are never returned. Acceptance: deterministic test fails if citation IDs or repository boundaries are violated.
