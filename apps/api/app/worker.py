"""Long-running GitHub synchronisation worker. Run as a separate process/container."""

import logging
import os
import time
from datetime import datetime, timezone
from urllib.parse import urlparse
import httpx
from sqlalchemy import select
from .db import SessionLocal
from .models import Repository, TrackedPR, IngestionRun
from .services.github import sync_repository, discover_repositories

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
_last_discovery_monotonic = 0.0
log = logging.getLogger("issuescout.worker")


def refresh_tracked_prs(db):
    rows = db.scalars(
        select(TrackedPR).where(TrackedPR.status.in_(["open", "tracking", "closed"]))
    ).all()
    updated = 0
    token = os.getenv("GITHUB_TOKEN")
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    with httpx.Client(timeout=15, headers=headers) as client:
        for row in rows:
            try:
                parsed = urlparse(row.url)
                parts = parsed.path.strip("/").split("/")
                if len(parts) < 4 or parts[2] != "pull":
                    continue
                response = client.get(
                    f"https://api.github.com/repos/{parts[0]}/{parts[1]}/pulls/{parts[3]}"
                )
                response.raise_for_status()
                data = response.json()
                row.title = data.get("title", row.title)
                row.repository = f"{parts[0]}/{parts[1]}"
                row.number = data.get("number")
                row.status = "merged" if data.get("merged") else data.get("state", "open")
                row.updated_at = datetime.now(timezone.utc)
                updated += 1
            except Exception as exc:
                log.warning("PR refresh failed for %s: %s", row.url, type(exc).__name__)
    db.commit()
    return updated


def run_once():
    global _last_discovery_monotonic
    with SessionLocal() as db:
        repos = db.scalars(
            select(Repository)
            .order_by(Repository.last_synced_at.asc().nullsfirst())
            .limit(int(os.getenv("SYNC_REPOSITORIES_PER_CYCLE", "50")))
        ).all()
        synced = 0
        for repo in repos:
            owner, name = repo.owner, repo.name
            run = IngestionRun(repository=f"{owner}/{name}", status="running")
            db.add(run)
            try:
                result = sync_repository(
                    db, owner, name, max_pages=int(os.getenv("SYNC_MAX_PAGES", "5"))
                )
                run.status = result["status"]
                run.upserted = result.get("upserted", 0)
                run.finished_at = datetime.now(timezone.utc)
                synced += 1
            except Exception as exc:
                db.rollback()
                run = IngestionRun(
                    repository=f"{owner}/{name}",
                    status="failed",
                    error=type(exc).__name__,
                    finished_at=datetime.now(timezone.utc),
                )
                db.add(run)
                log.exception("Repository sync failed: %s/%s", owner, name)
            db.commit()
        discovery_interval = int(os.getenv("DISCOVERY_INTERVAL_SECONDS", "21600"))
        now = time.monotonic()
        if _last_discovery_monotonic == 0 or now - _last_discovery_monotonic >= discovery_interval:
            discovery_ok = True
            with SessionLocal() as discovery_db:
                queries = [
                    x.strip()
                    for x in os.getenv(
                        "GITHUB_DISCOVERY_QUERIES", "stars:>1000 archived:false"
                    ).split(";")
                    if x.strip()
                ]
                for query in queries:
                    try:
                        discover_repositories(discovery_db, query, per_page=30, pages=1)
                    except Exception:
                        discovery_ok = False
                        log.exception("Repository discovery failed for query %s", query)
            if discovery_ok:
                _last_discovery_monotonic = now
        prs = refresh_tracked_prs(db)
        log.info("Cycle complete: synced=%s tracked_prs_refreshed=%s", synced, prs)


def main():
    interval = max(60, int(os.getenv("SYNC_INTERVAL_SECONDS", "900")))
    log.info("IssueScout sync worker started; interval=%ss", interval)
    while True:
        started = time.monotonic()
        try:
            run_once()
        except Exception:
            log.exception("Sync cycle failed")
        time.sleep(max(5, interval - (time.monotonic() - started)))


if __name__ == "__main__":
    main()
