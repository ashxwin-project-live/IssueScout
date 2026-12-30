# ADR 0002: Poll GitHub rather than relying on webhooks

- Status: Accepted
- Decision: Use scheduled/administrator-triggered polling with ETags and bounded pagination.
- Context: IssueScout indexes public repositories it does not administer and cannot install webhooks on them.
- Consequences: Ingestion is eventually consistent and subject to GitHub API quotas. Polling cadence and worker orchestration remain future work.
