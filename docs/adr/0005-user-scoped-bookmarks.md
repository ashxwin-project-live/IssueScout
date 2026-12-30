# ADR 0005: User-scoped saved issues

- Status: Accepted
- Decision: Model saved issues with both `user_id` and `issue_id`, plus a unique constraint.
- Context: A global bookmark table would leak one contributor's saved list to everyone.
- Consequences: Reads and writes must always include the authenticated user ID. Account deletion cascades user-owned data but preserves public catalogue data.
