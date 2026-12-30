# AI usage disclosure

This project was developed with AI assistance. AI-generated contributions include portions of the FastAPI routes and services, SQLAlchemy models, migration setup, Next.js UI, CSS design system, tests and documentation.

The implementation was iteratively inspected and edited. Verification actually performed in the available runtime is recorded in `docs/PROGRESS.md`: fifteen backend tests passed, Python byte-compilation passed, and the initial Alembic migration upgraded a clean SQLite database. The frontend dependency installation timed out, and the environment could not reach package indexes; therefore frontend build/typecheck, Ruff lint, Docker Compose startup, live GitHub OAuth/ingestion, Ollama and PostgreSQL/Redis integration are not claimed as verified.

Before presenting this as independently authored engineering work, the project owner should review every module, understand the security and data model decisions, run the full checks on their own machine, and document the changes they personally make. Do not claim AI-generated code as wholly hand-written.
