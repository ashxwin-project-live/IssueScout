import hashlib
import os
import random
import time
from datetime import datetime, timezone
from urllib.parse import urlparse
import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..models import Repository, Issue

BASE = os.getenv("GITHUB_API_BASE", "https://api.github.com")


def _date(value: str | None):
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _headers(etag: str | None = None):
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "IssueScout/1.0",
    }
    if token := os.getenv("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {token}"
    if etag:
        headers["If-None-Match"] = etag
    return headers


def _get(client: httpx.Client, url: str, params=None, headers=None):
    for attempt in range(4):
        response = client.get(url, params=params, headers=headers)
        if response.status_code == 304:
            return response
        if response.status_code not in (403, 429, 500, 502, 503, 504):
            response.raise_for_status()
            return response
        reset = response.headers.get("X-RateLimit-Reset")
        if (
            response.status_code == 403
            and response.headers.get("X-RateLimit-Remaining") == "0"
            and reset
        ):
            delay = max(1, min(60, int(reset) - int(time.time())))
        else:
            delay = min(16, 2**attempt) + random.random()
        if attempt == 3:
            response.raise_for_status()
        time.sleep(delay)
    raise RuntimeError("GitHub request retry limit reached")


def sync_repository(db: Session, owner: str, name: str, max_pages: int = 5) -> dict:
    if not owner or not name or any(x in owner + name for x in ("..", "/", "\\")):
        raise ValueError("Invalid repository owner or name")
    repo = db.scalar(select(Repository).where(Repository.owner == owner, Repository.name == name))
    if repo is None:
        repo = Repository(owner=owner, name=name)
        db.add(repo)
        db.flush()
    with httpx.Client(timeout=25, follow_redirects=False) as client:
        meta = _get(client, f"{BASE}/repos/{owner}/{name}", headers=_headers())
        repo_data = meta.json()
        repo.html_url = repo_data.get("html_url", "")
        repo.description = repo_data.get("description") or ""
        repo.language = repo_data.get("language")
        repo.license = (repo_data.get("license") or {}).get("spdx_id")
        params = {"state": "all", "per_page": 100, "sort": "updated", "direction": "desc"}
        response = _get(
            client,
            f"{BASE}/repos/{owner}/{name}/issues",
            params=params,
            headers=_headers(repo.etag),
        )
        if response.status_code == 304:
            repo.last_synced_at = datetime.now(timezone.utc)
            db.commit()
            return {"repository": f"{owner}/{name}", "status": "not_modified", "upserted": 0}
        issues_etag = response.headers.get("ETag")
        pages = 0
        count = 0
        while response is not None and pages < max_pages:
            pages += 1
            for item in response.json():
                if "pull_request" in item:
                    continue
                labels = [x.get("name", "") for x in item.get("labels", [])]
                body = item.get("body") or ""
                digest = hashlib.sha256(
                    (item.get("title", "") + body + "|".join(labels)).encode()
                ).hexdigest()
                issue = db.scalar(
                    select(Issue).where(
                        Issue.repository_id == repo.id, Issue.number == item["number"]
                    )
                )
                values = dict(
                    title=item["title"],
                    body=body,
                    html_url=item["html_url"],
                    state=item["state"],
                    labels=labels,
                    assignee=(item.get("assignee") or {}).get("login"),
                    comments=item.get("comments", 0),
                    created_at=_date(item.get("created_at")),
                    updated_at=_date(item.get("updated_at")),
                    content_hash=digest,
                )
                if issue is None:
                    db.add(Issue(repository_id=repo.id, number=item["number"], **values))
                else:
                    for key, value in values.items():
                        setattr(issue, key, value)
                count += 1
            next_url = None
            for part in response.headers.get("Link", "").split(","):
                if 'rel="next"' in part:
                    next_url = part[part.find("<") + 1 : part.find(">")]
            if next_url and urlparse(next_url).netloc == urlparse(BASE).netloc:
                response = _get(client, next_url, headers=_headers())
            else:
                response = None
        repo.etag = issues_etag
        repo.last_synced_at = datetime.now(timezone.utc)
        db.commit()
        return {
            "repository": f"{owner}/{name}",
            "status": "synced",
            "upserted": count,
            "pages": pages,
        }


def discover_repositories(db: Session, query: str, per_page: int = 30, pages: int = 1) -> dict:
    """Discover public repositories matching a GitHub search query and sync new ones."""
    if not query.strip():
        return {"discovered": 0, "synced": 0}
    discovered = synced = 0
    with httpx.Client(timeout=25, follow_redirects=False) as client:
        for page in range(1, max(1, min(pages, 3)) + 1):
            response = _get(
                client,
                f"{BASE}/search/repositories",
                params={
                    "q": query,
                    "sort": "updated",
                    "order": "desc",
                    "per_page": min(100, max(1, per_page)),
                    "page": page,
                },
                headers=_headers(),
            )
            for item in response.json().get("items", []):
                owner, name = item.get("owner", {}).get("login"), item.get("name")
                if not owner or not name or item.get("archived") or item.get("disabled"):
                    continue
                discovered += 1
                existing = db.scalar(
                    select(Repository).where(Repository.owner == owner, Repository.name == name)
                )
                if existing is None:
                    sync_repository(db, owner, name, max_pages=2)
                    synced += 1
    return {"discovered": discovered, "synced": synced}
