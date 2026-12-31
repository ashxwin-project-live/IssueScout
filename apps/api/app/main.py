import os
import secrets
import time
import hashlib
import hmac
from datetime import datetime, timezone
from urllib.parse import urlencode
import httpx
from fastapi import FastAPI, Depends, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from starlette.middleware.sessions import SessionMiddleware
from sqlalchemy import select, or_, func, cast, String
from sqlalchemy.orm import Session, joinedload
from .db import Base, engine, get_db
from .models import (
    Issue,
    Repository,
    SavedIssue,
    User,
    UserSkill,
    TrackedPR,
    IngestionRun,
    Interaction,
    WebhookDelivery,
)
from .schemas import IssueOut, SearchResponse, SkillsUpdate, TrackedPRIn, InteractionIn
from .services.github import sync_repository, discover_repositories
from .services.documents import sync_repository_docs
from .services.briefs import build_brief
from .core.security import current_user, csrf_token, require_csrf, encrypt_token, decrypt_token

if os.getenv("AUTO_CREATE_SCHEMA", "true").lower() == "true":
    Base.metadata.create_all(bind=engine)
if os.getenv("ENVIRONMENT") == "production":
    if not os.getenv("SESSION_SECRET") or os.getenv("COOKIE_SECURE", "false").lower() != "true":
        raise RuntimeError("Production requires SESSION_SECRET and COOKIE_SECURE=true")
app = FastAPI(
    title="IssueScout API",
    version="1.0.0",
    description="Discover, understand and track open-source contributions.",
)
origins = [
    x.strip() for x in os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",") if x.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-CSRF-Token", "X-Admin-Key"],
)
app.add_middleware(
    SessionMiddleware,
    secret_key=os.getenv("SESSION_SECRET", "local-development-only-change-me"),
    same_site="lax",
    https_only=os.getenv("COOKIE_SECURE", "false").lower() == "true",
    session_cookie="issuescout_session",
    max_age=60 * 60 * 24 * 14,
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if request.url.path.startswith("/api/") or request.url.path.startswith("/auth/"):
        response.headers["Cache-Control"] = "no-store"
    return response


# Redis-backed token bucket (atomic Lua); local in-memory fallback is
# deliberately development-only.
_BUCKET_LUA = """
local current = redis.call('HMGET', KEYS[1], 'tokens', 'updated')
local tokens = tonumber(current[1]) or tonumber(ARGV[1])
local updated = tonumber(current[2]) or tonumber(ARGV[2])
local now = tonumber(ARGV[2]); local capacity = tonumber(ARGV[1]); local rate = tonumber(ARGV[3])
 tokens = math.min(capacity, tokens + math.max(0, now-updated)*rate)
local allowed = 0
if tokens >= 1 then tokens = tokens - 1; allowed = 1 end
redis.call('HMSET', KEYS[1], 'tokens', tokens, 'updated', now); redis.call('EXPIRE', KEYS[1], 3600)
return {allowed, math.ceil((1-tokens)/rate)}
"""
_local_buckets: dict[str, tuple[float, float]] = {}


def _rate_limit(request: Request):
    key = request.client.host if request.client else "unknown"
    now = time.time()
    capacity = 90
    rate = 1.5

    def local_fallback():
        tokens, updated = _local_buckets.get(key, (capacity, now))
        tokens = min(capacity, tokens + (now - updated) * rate)
        if tokens < 1:
            raise HTTPException(429, "Rate limit exceeded", headers={"Retry-After": "1"})
        _local_buckets[key] = (tokens - 1, now)

    try:
        import redis

        client = redis.Redis.from_url(
            os.getenv("REDIS_URL", "redis://localhost:6379/0"), socket_connect_timeout=0.2
        )
        allowed, retry = client.eval(
            _BUCKET_LUA, 1, f"issuescout:bucket:{key}", capacity, now, rate
        )
        if not allowed:
            raise HTTPException(429, "Rate limit exceeded", headers={"Retry-After": str(retry)})
    except ImportError:
        local_fallback()
    except HTTPException:
        raise
    except Exception:
        if os.getenv("ENVIRONMENT") == "production":
            raise HTTPException(503, "Rate limiter unavailable")
        local_fallback()


@app.get("/health")
def health():
    return {"status": "ok", "version": "1.0.0"}


@app.get("/ready")
def ready(db: Session = Depends(get_db)):
    db.execute(select(1))
    return {"status": "ready", "database": "ok"}


@app.get("/api/v1/sync-status")
def sync_status(db: Session = Depends(get_db)):
    total = db.scalar(select(func.count()).select_from(Repository)) or 0
    synced = (
        db.scalar(
            select(func.count())
            .select_from(Repository)
            .where(Repository.last_synced_at.is_not(None))
        )
        or 0
    )
    latest = db.scalar(select(func.max(Repository.last_synced_at)))
    failed = (
        db.scalar(
            select(func.count()).select_from(IngestionRun).where(IngestionRun.status == "failed")
        )
        or 0
    )
    return {
        "repositories_indexed": total,
        "repositories_synced": synced,
        "last_successful_sync": latest,
        "failed_runs": failed,
        "webhook_endpoint_configured": bool(os.getenv("GITHUB_WEBHOOK_SECRET")),
        "mode": "scheduled_polling_with_optional_webhooks",
        "freshness_note": "Webhook updates are near-real-time for installed repositories; scheduled polling reconciles the indexed catalogue.",
    }


@app.post("/api/v1/webhooks/github")
async def github_webhook(request: Request, db: Session = Depends(get_db)):
    secret = os.getenv("GITHUB_WEBHOOK_SECRET")
    if not secret:
        raise HTTPException(503, "GitHub webhook secret is not configured")
    body = await request.body()
    if len(body) > 5 * 1024 * 1024:
        raise HTTPException(413, "Webhook payload too large")
    signature = request.headers.get("X-Hub-Signature-256", "")
    expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(signature, expected):
        raise HTTPException(401, "Invalid webhook signature")
    delivery = request.headers.get("X-GitHub-Delivery", "")
    event = request.headers.get("X-GitHub-Event", "")
    if not delivery or not event:
        raise HTTPException(400, "Missing GitHub delivery or event header")
    if db.scalar(select(WebhookDelivery).where(WebhookDelivery.delivery_id == delivery)):
        return {"received": True, "duplicate": True}
    payload = await request.json()
    repo_data = payload.get("repository") or {}
    full_name = repo_data.get("full_name")
    db.add(WebhookDelivery(delivery_id=delivery, event=event, repository=full_name))
    if event == "issues" and full_name:
        owner, name = full_name.split("/", 1)
        repo = db.scalar(
            select(Repository).where(Repository.owner == owner, Repository.name == name)
        )
        item = payload.get("issue") or {}
        if repo and item and "pull_request" not in item:
            issue = db.scalar(
                select(Issue).where(
                    Issue.repository_id == repo.id, Issue.number == item.get("number")
                )
            )
            action = payload.get("action")
            if action in {
                "opened",
                "edited",
                "closed",
                "reopened",
                "labeled",
                "unlabeled",
                "assigned",
                "unassigned",
            }:
                labels = [x.get("name", "") for x in item.get("labels", [])]
                body_text = item.get("body") or ""
                digest = hashlib.sha256(
                    (item.get("title", "") + body_text + "|".join(labels)).encode()
                ).hexdigest()
                values = dict(
                    title=item.get("title", ""),
                    body=body_text,
                    html_url=item.get("html_url", ""),
                    state=item.get("state", "open"),
                    labels=labels,
                    assignee=(item.get("assignee") or {}).get("login"),
                    comments=item.get("comments", 0),
                    updated_at=datetime.fromisoformat(item["updated_at"].replace("Z", "+00:00"))
                    if item.get("updated_at")
                    else datetime.now(timezone.utc),
                    content_hash=digest,
                )
                if issue is None:
                    created = (
                        datetime.fromisoformat(item["created_at"].replace("Z", "+00:00"))
                        if item.get("created_at")
                        else datetime.now(timezone.utc)
                    )
                    db.add(
                        Issue(
                            repository_id=repo.id,
                            number=item["number"],
                            created_at=created,
                            **values,
                        )
                    )
                else:
                    for key, value in values.items():
                        setattr(issue, key, value)
                repo.last_synced_at = datetime.now(timezone.utc)
    elif event == "issue_comment" and full_name:
        owner, name = full_name.split("/", 1)
        repo = db.scalar(
            select(Repository).where(Repository.owner == owner, Repository.name == name)
        )
        item = payload.get("issue") or {}
        if repo and item and "pull_request" not in item:
            issue = db.scalar(
                select(Issue).where(
                    Issue.repository_id == repo.id, Issue.number == item.get("number")
                )
            )
            if issue:
                issue.comments = item.get("comments", issue.comments)
                issue.updated_at = (
                    datetime.fromisoformat(item["updated_at"].replace("Z", "+00:00"))
                    if item.get("updated_at")
                    else datetime.now(timezone.utc)
                )
                repo.last_synced_at = datetime.now(timezone.utc)
    elif event == "pull_request" and full_name:
        pr_data = payload.get("pull_request") or {}
        number = pr_data.get("number")
        if number:
            rows = db.scalars(
                select(TrackedPR).where(
                    TrackedPR.repository == full_name, TrackedPR.number == number
                )
            ).all()
            for row in rows:
                row.title = pr_data.get("title", row.title)
                row.status = "merged" if pr_data.get("merged") else pr_data.get("state", row.status)
                row.updated_at = datetime.now(timezone.utc)
    db.commit()
    return {"received": True, "event": event, "repository": full_name}


@app.get("/api/v1/csrf")
def get_csrf(request: Request):
    return {"csrf_token": csrf_token(request)}


@app.get("/auth/github")
def github_login(request: Request):
    client_id = os.getenv("GITHUB_CLIENT_ID")
    if not client_id:
        raise HTTPException(503, "GitHub OAuth is not configured")
    if not os.getenv("TOKEN_ENCRYPTION_KEY"):
        raise HTTPException(503, "Token encryption is not configured")
    state = secrets.token_urlsafe(32)
    request.session["oauth_state"] = state
    callback = os.getenv("GITHUB_CALLBACK_URL", "http://localhost:8000/auth/callback")
    return RedirectResponse(
        "https://github.com/login/oauth/authorize?"
        + urlencode(
            {"client_id": client_id, "redirect_uri": callback, "scope": "read:user", "state": state}
        ),
        302,
    )


@app.get("/auth/callback")
def github_callback(request: Request, code: str, state: str, db: Session = Depends(get_db)):
    if not secrets.compare_digest(str(request.session.pop("oauth_state", "")), state):
        raise HTTPException(400, "OAuth state mismatch")
    payload = {
        "client_id": os.getenv("GITHUB_CLIENT_ID"),
        "client_secret": os.getenv("GITHUB_CLIENT_SECRET"),
        "code": code,
    }
    with httpx.Client(timeout=15) as client:
        token_response = client.post(
            "https://github.com/login/oauth/access_token",
            data=payload,
            headers={"Accept": "application/json"},
        )
        token_response.raise_for_status()
        token_data = token_response.json()
        if not token_data.get("access_token"):
            print(
                "GitHub OAuth diagnostic:",
                {
                    "error": token_data.get("error"),
                    "error_description": token_data.get("error_description"),
                    "error_uri": token_data.get("error_uri"),
                },
                flush=True,
            )
            raise HTTPException(401, "GitHub authorization failed")
        user_response = client.get(
            "https://api.github.com/user",
            headers={
                "Authorization": f"Bearer {token_data['access_token']}",
                "Accept": "application/vnd.github+json",
            },
        )
        user_response.raise_for_status()
        profile = user_response.json()
    user = db.scalar(select(User).where(User.github_id == profile["id"]))
    if user is None:
        user = User(github_id=profile["id"], login=profile["login"])
        db.add(user)
    user.login = profile["login"]
    user.avatar_url = profile.get("avatar_url")
    user.encrypted_token = encrypt_token(token_data["access_token"])
    db.commit()
    request.session.clear()
    request.session["user_id"] = user.id
    csrf_token(request)
    return RedirectResponse(
        os.getenv("WEB_APP_URL", "http://localhost:3000") + "/?signed_in=1", 303
    )


@app.post("/auth/logout")
def logout(request: Request):
    require_csrf(request)
    request.session.clear()
    return {"signed_out": True}


@app.get("/api/v1/me")
def me(request: Request, db: Session = Depends(get_db)):
    user = current_user(request, db)
    return {
        "id": user.id,
        "login": user.login,
        "avatar_url": user.avatar_url,
        "skills": [{"name": s.name, "level": s.level, "source": s.source} for s in user.skills],
    }


@app.put("/api/v1/me/skills")
def update_skills(payload: SkillsUpdate, request: Request, db: Session = Depends(get_db)):
    require_csrf(request)
    user = current_user(request, db)
    names = list(dict.fromkeys(x.strip().lower() for x in payload.skills if x.strip()))
    if len(names) > 40:
        raise HTTPException(422, "At most 40 skills are allowed")
    user.skills.clear()
    user.skills.extend(UserSkill(name=x[:80], level=2, source="manual") for x in names)
    db.commit()
    return {"skills": names}


@app.delete("/api/v1/me")
def delete_me(request: Request, db: Session = Depends(get_db)):
    require_csrf(request)
    user = current_user(request, db)
    db.delete(user)
    db.commit()
    request.session.clear()
    return {"deleted": True}


@app.get("/api/v1/issues", response_model=SearchResponse)
def list_issues(
    request: Request,
    q: str = "",
    language: str | None = None,
    label: str | None = None,
    owner: str | None = None,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    sort: str = "recent",
    db: Session = Depends(get_db),
):
    _rate_limit(request)
    query = (
        select(Issue)
        .options(joinedload(Issue.repository))
        .join(Repository)
        .where(Issue.state == "open", Issue.assignee.is_(None))
    )
    if q.strip():
        term = f"%{q.strip()[:100]}%"
        query = query.where(
            or_(
                Issue.title.ilike(term),
                Issue.body.ilike(term),
                Repository.name.ilike(term),
                Repository.owner.ilike(term),
            )
        )
    if language:
        query = query.where(Repository.language.ilike(language[:80]))
    if label:
        query = query.where(cast(Issue.labels, String).ilike(f"%{label[:80]}%"))
    if owner:
        query = query.where(Repository.owner.ilike(owner[:100]))
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    ordering = (
        Issue.created_at.desc().nullslast()
        if sort == "newest"
        else Issue.updated_at.desc().nullslast()
    )
    items = (
        db.scalars(query.order_by(ordering, Issue.id.desc()).offset(offset).limit(limit))
        .unique()
        .all()
    )
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@app.get("/api/v1/issues/{issue_id}", response_model=IssueOut)
def get_issue(issue_id: int, db: Session = Depends(get_db)):
    issue = db.scalar(
        select(Issue).options(joinedload(Issue.repository)).where(Issue.id == issue_id)
    )
    if issue is None:
        raise HTTPException(404, "Issue not found")
    return issue


@app.get("/api/v1/recommendations")
def recommendations(
    request: Request, limit: int = Query(20, ge=1, le=50), db: Session = Depends(get_db)
):
    user = current_user(request, db)
    skills = {s.name.lower() for s in user.skills}
    issues = (
        db.scalars(
            select(Issue)
            .options(joinedload(Issue.repository))
            .where(Issue.state == "open", Issue.assignee.is_(None))
            .order_by(Issue.updated_at.desc())
            .limit(500)
        )
        .unique()
        .all()
    )
    saved = {x.issue_id for x in user.saved_issues}
    dismissed = set(
        db.scalars(
            select(Interaction.issue_id).where(
                Interaction.user_id == user.id, Interaction.interaction_type == "dismiss"
            )
        ).all()
    )
    ranked = []
    for issue in issues:
        text = (
            issue.title
            + " "
            + issue.body
            + " "
            + " ".join(issue.labels)
            + " "
            + (issue.repository.language or "")
        ).lower()
        overlap = sorted(s for s in skills if s in text)
        beginner = any(
            x in " ".join(issue.labels).lower()
            for x in ("good first issue", "beginner", "help wanted")
        )
        reasons = [f"Matches your skill: {x}" for x in overlap[:3]] + (
            ["Tagged as beginner-friendly or help wanted"] if beginner else []
        )
        score = len(overlap) * 2 + (1 if beginner else 0) - (min(issue.comments, 50) / 100)
        if issue.id not in saved and issue.id not in dismissed:
            ranked.append((score, issue, reasons or ["Recently updated open issue"]))
    ranked.sort(
        key=lambda x: (x[0], x[1].updated_at.timestamp() if x[1].updated_at else 0), reverse=True
    )
    return {
        "items": [
            {
                "issue": IssueOut.model_validate(i).model_dump(mode="json"),
                "score": round(s, 3),
                "reasons": r,
            }
            for s, i, r in ranked[:limit]
        ],
        "ranker_version": "transparent-heuristic-v1",
        "note": "A deterministic baseline, not a trained ML model.",
    }


@app.post("/api/v1/issues/{issue_id}/save")
def save_issue(issue_id: int, request: Request, db: Session = Depends(get_db)):
    require_csrf(request)
    user = current_user(request, db)
    if db.get(Issue, issue_id) is None:
        raise HTTPException(404, "Issue not found")
    saved = db.scalar(
        select(SavedIssue).where(SavedIssue.user_id == user.id, SavedIssue.issue_id == issue_id)
    )
    if saved is None:
        db.add(SavedIssue(user_id=user.id, issue_id=issue_id))
        db.commit()
    return {"saved": True, "issue_id": issue_id}


@app.delete("/api/v1/issues/{issue_id}/save")
def unsave_issue(issue_id: int, request: Request, db: Session = Depends(get_db)):
    require_csrf(request)
    user = current_user(request, db)
    saved = db.scalar(
        select(SavedIssue).where(SavedIssue.user_id == user.id, SavedIssue.issue_id == issue_id)
    )
    if saved:
        db.delete(saved)
        db.commit()
    return {"saved": False, "issue_id": issue_id}


@app.post("/api/v1/interactions")
def interaction(payload: InteractionIn, request: Request, db: Session = Depends(get_db)):
    require_csrf(request)
    user = current_user(request, db)
    if db.get(Issue, payload.issue_id) is None:
        raise HTTPException(404, "Issue not found")
    if payload.type == "save":
        if not db.scalar(
            select(SavedIssue).where(
                SavedIssue.user_id == user.id, SavedIssue.issue_id == payload.issue_id
            )
        ):
            db.add(SavedIssue(user_id=user.id, issue_id=payload.issue_id))
    if payload.type == "dismiss":
        saved = db.scalar(
            select(SavedIssue).where(
                SavedIssue.user_id == user.id, SavedIssue.issue_id == payload.issue_id
            )
        )
        if saved:
            saved.dismissed = True
    db.add(
        Interaction(
            user_id=user.id,
            issue_id=payload.issue_id,
            interaction_type=payload.type,
            position=payload.position,
            ranker_version=payload.ranker_version,
        )
    )
    db.commit()
    return {"recorded": True, "type": payload.type}


@app.get("/api/v1/saved")
def saved_issues(request: Request, db: Session = Depends(get_db)):
    user = current_user(request, db)
    rows = (
        db.scalars(
            select(SavedIssue)
            .options(joinedload(SavedIssue.issue).joinedload(Issue.repository))
            .where(SavedIssue.user_id == user.id, SavedIssue.dismissed.is_(False))
            .order_by(SavedIssue.saved_at.desc())
        )
        .unique()
        .all()
    )
    return {"items": [IssueOut.model_validate(row.issue).model_dump(mode="json") for row in rows]}


@app.post("/api/v1/tracked-prs")
def add_tracked_pr(payload: TrackedPRIn, request: Request, db: Session = Depends(get_db)):
    require_csrf(request)
    user = current_user(request, db)
    url = str(payload.url)
    import re

    if not re.fullmatch(
        r"https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/pull/[1-9][0-9]*/?", url
    ):
        raise HTTPException(422, "Enter a GitHub pull request URL")
    existing = db.scalar(
        select(TrackedPR).where(TrackedPR.user_id == user.id, TrackedPR.url == url)
    )
    if existing:
        return {"id": existing.id, "status": existing.status}
    pr = TrackedPR(user_id=user.id, url=url, status="tracking")
    db.add(pr)
    db.flush()
    try:
        token = decrypt_token(user.encrypted_token) if user.encrypted_token else None
        with httpx.Client(timeout=10) as client:
            headers = {"Accept": "application/vnd.github+json"}
            if token:
                headers["Authorization"] = f"Bearer {token}"
            res = client.get(
                "https://api.github.com/repos/"
                + "/".join(url.split("github.com/")[1].split("/")[:2])
                + "/pulls/"
                + url.split("/pull/")[1].split("/")[0],
                headers=headers,
            )
            res.raise_for_status()
            data = res.json()
            pr.title = data.get("title", "")
            pr.repository = "/".join(url.split("github.com/")[1].split("/")[:2])
            pr.number = data.get("number")
            pr.status = "merged" if data.get("merged") else data.get("state", "open")
    except Exception:
        pr.status = "tracking"  # preserve manual tracking when GitHub lookup is unavailable
    db.commit()
    return {"id": pr.id, "status": pr.status, "title": pr.title}


@app.get("/api/v1/tracked-prs")
def list_tracked_prs(request: Request, db: Session = Depends(get_db)):
    user = current_user(request, db)
    rows = db.scalars(
        select(TrackedPR).where(TrackedPR.user_id == user.id).order_by(TrackedPR.updated_at.desc())
    ).all()
    return {
        "items": [
            {
                "id": x.id,
                "url": x.url,
                "title": x.title,
                "repository": x.repository,
                "number": x.number,
                "status": x.status,
            }
            for x in rows
        ]
    }


@app.delete("/api/v1/tracked-prs/{pr_id}")
def delete_tracked_pr(pr_id: int, request: Request, db: Session = Depends(get_db)):
    require_csrf(request)
    user = current_user(request, db)
    row = db.scalar(select(TrackedPR).where(TrackedPR.id == pr_id, TrackedPR.user_id == user.id))
    if row:
        db.delete(row)
        db.commit()
    return {"deleted": True}


@app.post("/api/v1/admin/repos/{owner}/{name}/sync")
def sync_repo(owner: str, name: str, request: Request, db: Session = Depends(get_db)):
    expected = os.getenv("ADMIN_API_KEY")
    if not expected or not secrets.compare_digest(request.headers.get("x-admin-key", ""), expected):
        raise HTTPException(403, "Admin API key required")
    run = IngestionRun(repository=f"{owner}/{name}", status="running")
    db.add(run)
    db.commit()
    try:
        result = sync_repository(db, owner, name)
        run.status = result["status"]
        run.upserted = result.get("upserted", 0)
        run.finished_at = datetime.now(timezone.utc)
        db.commit()
        return result
    except Exception as exc:
        db.rollback()
        run = IngestionRun(
            repository=f"{owner}/{name}",
            status="failed",
            error=type(exc).__name__,
            finished_at=datetime.now(timezone.utc),
        )
        db.add(run)
        db.commit()
        raise HTTPException(502, "GitHub ingestion failed") from exc


@app.post("/api/v1/admin/discover")
def admin_discover(
    request: Request,
    q: str = Query("stars:>100 archived:false", min_length=3, max_length=200),
    db: Session = Depends(get_db),
):
    expected = os.getenv("ADMIN_API_KEY")
    if not expected or not secrets.compare_digest(request.headers.get("x-admin-key", ""), expected):
        raise HTTPException(403, "Admin API key required")
    try:
        return discover_repositories(db, q, per_page=30, pages=1)
    except Exception as exc:
        raise HTTPException(502, "GitHub repository discovery failed") from exc


@app.get("/api/v1/admin/ingestion-runs")
def ingestion_runs(request: Request, db: Session = Depends(get_db)):
    expected = os.getenv("ADMIN_API_KEY")
    if not expected or not secrets.compare_digest(request.headers.get("x-admin-key", ""), expected):
        raise HTTPException(403, "Admin API key required")
    rows = db.scalars(
        select(IngestionRun).order_by(IngestionRun.started_at.desc()).limit(100)
    ).all()
    return {
        "items": [
            {
                "id": x.id,
                "repository": x.repository,
                "status": x.status,
                "upserted": x.upserted,
                "error": x.error,
                "started_at": x.started_at,
                "finished_at": x.finished_at,
            }
            for x in rows
        ]
    }


@app.post("/api/v1/issues/{issue_id}/brief")
def issue_brief(issue_id: int, request: Request, db: Session = Depends(get_db)):
    _rate_limit(request)
    try:
        return build_brief(db, issue_id)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


@app.post("/api/v1/admin/repos/{owner}/{name}/documents/sync")
def sync_repo_documents(owner: str, name: str, request: Request, db: Session = Depends(get_db)):
    expected = os.getenv("ADMIN_API_KEY")
    if not expected or not secrets.compare_digest(request.headers.get("x-admin-key", ""), expected):
        raise HTTPException(403, "Admin API key required")
    try:
        return sync_repository_docs(db, owner, name)
    except Exception as exc:
        raise HTTPException(502, "Repository documentation ingestion failed") from exc
