from collections.abc import Generator
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.db import Base, get_db
from app.models import Issue, Repository, User, UserSkill
import app.main as main


@pytest.fixture()
def client() -> Generator[TestClient, None, None]:
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    Base.metadata.create_all(engine)

    def override_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    main.app.dependency_overrides[get_db] = override_db
    with TestingSession() as db:
        repo = Repository(
            owner="acme",
            name="demo",
            html_url="https://github.com/acme/demo",
            language="Python",
            description="Demo repo",
        )
        db.add(repo)
        db.flush()
        db.add_all(
            [
                Issue(
                    repository_id=repo.id,
                    number=1,
                    title="Add parser tests",
                    body="Improve the Python parser",
                    html_url="https://github.com/acme/demo/issues/1",
                    labels=["good first issue"],
                    state="open",
                    comments=2,
                ),
                Issue(
                    repository_id=repo.id,
                    number=2,
                    title="Fix old parser",
                    body="Parser bug",
                    html_url="https://github.com/acme/demo/issues/2",
                    labels=["bug"],
                    state="closed",
                    comments=1,
                ),
            ]
        )
        user = User(github_id=1001, login="tester")
        db.add(user)
        db.flush()
        db.add(UserSkill(user_id=user.id, name="python", level=2, source="manual"))
        db.commit()
        main.app.state.test_user_id = user.id
    original_user, original_csrf = main.current_user, main.require_csrf

    def test_current_user(request, db):
        return db.get(User, main.app.state.test_user_id)

    main.current_user = test_current_user
    main.require_csrf = lambda request: None
    try:
        yield TestClient(main.app)
    finally:
        main.current_user, main.require_csrf = original_user, original_csrf
        main.app.dependency_overrides.clear()
        engine.dispose()


def test_health_and_readiness(client: TestClient):
    assert client.get("/health").json()["status"] == "ok"
    assert client.get("/ready").json()["status"] == "ready"


def test_search_excludes_closed_and_supports_filters(client: TestClient):
    response = client.get("/api/v1/issues", params={"q": "parser", "language": "Python"})
    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 1
    assert data["items"][0]["number"] == 1
    assert data["items"][0]["repository"]["name"] == "demo"


def test_user_saved_issues_are_scoped_and_idempotent(client: TestClient):
    issue_id = client.get("/api/v1/issues").json()["items"][0]["id"]
    assert client.post(f"/api/v1/issues/{issue_id}/save").json()["saved"] is True
    assert client.post(f"/api/v1/issues/{issue_id}/save").json()["saved"] is True
    saved = client.get("/api/v1/saved").json()["items"]
    assert len(saved) == 1 and saved[0]["id"] == issue_id
    assert client.delete(f"/api/v1/issues/{issue_id}/save").json()["saved"] is False
    assert client.get("/api/v1/saved").json()["items"] == []


def test_recommendations_explain_skill_overlap(client: TestClient):
    response = client.get("/api/v1/recommendations")
    assert response.status_code == 200
    assert response.json()["items"][0]["reasons"] == [
        "Matches your skill: python",
        "Tagged as beginner-friendly or help wanted",
    ]


def test_brief_fallback_is_explicit_and_cites_issue(client: TestClient):
    issue_id = client.get("/api/v1/issues").json()["items"][0]["id"]
    response = client.post(f"/api/v1/issues/{issue_id}/brief")
    assert response.status_code == 200
    brief = response.json()
    assert brief["model"] == "deterministic-fallback"
    assert brief["citations"][0]["id"] == "ISSUE"
    assert brief["ai_policy"]["detail"] == "not found in the repo docs"


def test_saved_issues_are_isolated_between_users(client: TestClient):
    issue_id = client.get("/api/v1/issues").json()["items"][0]["id"]
    client.post(f"/api/v1/issues/{issue_id}/save")
    from app.db import get_db

    db_gen = main.app.dependency_overrides[get_db]()
    db = next(db_gen)
    other = User(github_id=2002, login="another-user")
    db.add(other)
    db.commit()
    other_id = other.id
    db_gen.close()
    main.app.state.test_user_id = other_id
    assert client.get("/api/v1/saved").json()["items"] == []


def test_interactions_are_persisted_with_ranker_context(client: TestClient):
    from app.db import get_db
    from app.models import Interaction

    issue_id = client.get("/api/v1/issues").json()["items"][0]["id"]
    response = client.post(
        "/api/v1/interactions",
        json={
            "issue_id": issue_id,
            "type": "like",
            "position": 2,
            "ranker_version": "baseline-test",
        },
    )
    assert response.status_code == 200
    db_gen = main.app.dependency_overrides[get_db]()
    db = next(db_gen)
    row = db.query(Interaction).one()
    assert row.interaction_type == "like"
    assert row.position == 2
    assert row.ranker_version == "baseline-test"
    db_gen.close()


def test_admin_ingestion_requires_key_and_records_run(client: TestClient, monkeypatch):
    denied = client.get("/api/v1/admin/ingestion-runs")
    assert denied.status_code == 403
    monkeypatch.setenv("ADMIN_API_KEY", "test-admin-secret")
    monkeypatch.setattr(
        main,
        "sync_repository",
        lambda db, owner, name: {
            "repository": f"{owner}/{name}",
            "status": "synced",
            "upserted": 4,
        },
    )
    response = client.post(
        "/api/v1/admin/repos/acme/demo/sync", headers={"X-Admin-Key": "test-admin-secret"}
    )
    assert response.status_code == 200
    assert response.json()["upserted"] == 4
    runs = client.get("/api/v1/admin/ingestion-runs", headers={"X-Admin-Key": "test-admin-secret"})
    assert runs.status_code == 200
    assert runs.json()["items"][0]["repository"] == "acme/demo"


def test_dismissed_issue_is_removed_from_recommendations(client: TestClient):
    before = client.get("/api/v1/recommendations").json()["items"]
    assert before
    issue_id = before[0]["issue"]["id"]
    response = client.post("/api/v1/interactions", json={"issue_id": issue_id, "type": "dismiss"})
    assert response.status_code == 200
    after = client.get("/api/v1/recommendations").json()["items"]
    assert all(item["issue"]["id"] != issue_id for item in after)


def test_github_webhook_verifies_signature_and_deduplicates_issue_events(client, monkeypatch):
    import hashlib
    import hmac
    import json

    monkeypatch.setenv("GITHUB_WEBHOOK_SECRET", "webhook-test-secret")
    payload = {
        "action": "opened",
        "repository": {"full_name": "acme/demo"},
        "issue": {
            "number": 99,
            "title": "New live issue",
            "body": "Webhook-created issue",
            "html_url": "https://github.com/acme/demo/issues/99",
            "state": "open",
            "labels": [{"name": "good first issue"}],
            "assignee": None,
            "comments": 0,
            "created_at": "2026-12-28T12:00:00Z",
            "updated_at": "2026-12-28T12:00:00Z",
        },
    }
    body = json.dumps(payload).encode()
    signature = "sha256=" + hmac.new(b"webhook-test-secret", body, hashlib.sha256).hexdigest()
    headers = {
        "X-Hub-Signature-256": signature,
        "X-GitHub-Delivery": "delivery-99",
        "X-GitHub-Event": "issues",
    }
    first = client.post("/api/v1/webhooks/github", content=body, headers=headers)
    assert first.status_code == 200
    assert first.json()["received"] is True
    second = client.post("/api/v1/webhooks/github", content=body, headers=headers)
    assert second.status_code == 200 and second.json()["duplicate"] is True
    results = client.get("/api/v1/issues", params={"q": "New live issue"}).json()
    assert results["total"] == 1


def test_github_webhook_rejects_invalid_signature(client, monkeypatch):
    monkeypatch.setenv("GITHUB_WEBHOOK_SECRET", "webhook-test-secret")
    response = client.post(
        "/api/v1/webhooks/github",
        content=b"{}",
        headers={
            "X-Hub-Signature-256": "sha256=invalid",
            "X-GitHub-Delivery": "bad-delivery",
            "X-GitHub-Event": "issues",
        },
    )
    assert response.status_code == 401


def test_sync_status_reports_catalogue_freshness(client):
    response = client.get("/api/v1/sync-status")
    assert response.status_code == 200
    assert response.json()["repositories_indexed"] == 1
    assert response.json()["mode"] == "scheduled_polling_with_optional_webhooks"


def test_admin_repository_discovery_requires_admin_key(client, monkeypatch):
    assert client.post("/api/v1/admin/discover").status_code == 403
    monkeypatch.setenv("ADMIN_API_KEY", "test-admin-secret")
    monkeypatch.setattr(
        main,
        "discover_repositories",
        lambda db, query, per_page, pages: {"discovered": 10, "synced": 2},
    )
    response = client.post(
        "/api/v1/admin/discover?q=stars%3A%3E100", headers={"X-Admin-Key": "test-admin-secret"}
    )
    assert response.status_code == 200
    assert response.json() == {"discovered": 10, "synced": 2}
