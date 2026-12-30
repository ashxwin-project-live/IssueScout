# Engineering notes

## 1. Modular monolith

A modular monolith has one deployable backend but keeps business responsibilities separated into modules. It is simpler to develop and operate than microservices for this project's first version. A worker can later import the same service layer.

## 2. Idempotent ingestion

A sync can be repeated without duplicating rows because repositories have a unique `(owner, name)` constraint and issues have a unique `(repository_id, number)` constraint. GitHub ETags avoid downloading unchanged issue lists. Pagination is bounded, and transient failures use capped exponential backoff with jitter.

## 3. OAuth and user isolation

OAuth state protects the callback from login CSRF. The app requests only `read:user`. The access token is encrypted with Fernet before storage. User-owned records include `user_id`, and all read/write queries must scope by the authenticated user. Mutating requests also need a session-bound CSRF header.

## 4. Search and ranking

The current catalogue uses SQL filtering and offset pagination. Recommendations are a transparent baseline: keyword overlap with user skills, beginner/help-wanted labels, and a small comment-count penalty. A baseline is useful because a learned ranker should only replace it after repository-held-out evaluation demonstrates an improvement.

## 5. Retrieval and grounded briefs

Repository docs are split at Markdown headings and content-hashed. Retrieval is restricted to the same repository as the issue. Brief output carries source URLs. When the AI policy is absent, the response says `not found in the repo docs`. An optional Ollama provider has no tools or credentials; source content is untrusted. The deterministic fallback is always available.

## 6. Redis token bucket

A token bucket refills tokens at a fixed rate up to a capacity. Each request consumes one token. A Redis Lua script makes read/refill/check/write atomic, avoiding races between API workers. The in-memory fallback is only for development because each process would otherwise have a different bucket.

## Interview practice

1. Why is a modular monolith a better first architecture here than microservices? Explain which module boundaries still matter.
2. How do the unique constraints and ETags make repository ingestion idempotent? What happens when the process crashes halfway through a sync?
3. Why must a recommendation model be evaluated with repositories separated between train and test? What leakage would a random issue-level split create?
4. Explain the OAuth state parameter, HttpOnly session cookie, CSRF token and Fernet token encryption. Which threats does each address?
5. Why does the brief service retrieve only documents from the issue's repository? How would you validate that each generated claim is supported by its citation?

## Questions to answer in your own words

- Which part of the system has the highest operational risk, and why?
- What evidence would justify replacing the heuristic ranker with LightGBM?
- What would you change before exposing this app to the public internet?
