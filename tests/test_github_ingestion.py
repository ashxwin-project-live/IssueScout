from datetime import datetime, timezone
import httpx
from sqlalchemy import create_engine, select, func
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.db import Base
from app.models import Issue, Repository
import app.services.github as github


def test_repository_sync_is_idempotent(monkeypatch):
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    issue = {
        "number": 7,
        "title": "Add a useful test",
        "body": "Test the parser",
        "html_url": "https://github.com/acme/demo/issues/7",
        "state": "open",
        "labels": [{"name": "good first issue"}],
        "assignee": None,
        "comments": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }

    def handler(request):
        if request.url.path.endswith("/issues"):
            return httpx.Response(200, json=[issue], request=request)
        return httpx.Response(
            200,
            json={
                "html_url": "https://github.com/acme/demo",
                "language": "Python",
                "description": "demo",
                "license": {"spdx_id": "MIT"},
            },
            request=request,
        )

    real_client = httpx.Client
    monkeypatch.setattr(
        github.httpx,
        "Client",
        lambda **kwargs: real_client(transport=httpx.MockTransport(handler), **kwargs),
    )
    try:
        with Session() as db:
            first = github.sync_repository(db, "acme", "demo")
            second = github.sync_repository(db, "acme", "demo")
            assert first["upserted"] == 1
            assert second["upserted"] == 1
            assert db.scalar(select(func.count()).select_from(Repository)) == 1
            assert db.scalar(select(func.count()).select_from(Issue)) == 1
    finally:
        engine.dispose()


def test_repository_discovery_only_indexes_new_public_repositories(monkeypatch):
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    calls = []

    def handler(request):
        if request.url.path.endswith("/search/repositories"):
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "name": "fresh",
                            "owner": {"login": "acme"},
                            "archived": False,
                            "disabled": False,
                        },
                        {
                            "name": "archived",
                            "owner": {"login": "acme"},
                            "archived": True,
                            "disabled": False,
                        },
                    ]
                },
                request=request,
            )
        if request.url.path.endswith("/issues"):
            return httpx.Response(200, json=[], request=request)
        calls.append(request.url.path)
        return httpx.Response(
            200,
            json={
                "html_url": "https://github.com/acme/fresh",
                "language": "Python",
                "description": "fresh repo",
                "license": {"spdx_id": "MIT"},
            },
            request=request,
        )

    real_client = httpx.Client
    monkeypatch.setattr(
        github.httpx,
        "Client",
        lambda **kwargs: real_client(transport=httpx.MockTransport(handler), **kwargs),
    )
    try:
        with Session() as db:
            result = github.discover_repositories(db, "stars:>100 archived:false")
            assert result == {"discovered": 1, "synced": 1}
            assert db.scalar(select(func.count()).select_from(Repository)) == 1
            assert calls == ["/repos/acme/fresh"]
    finally:
        engine.dispose()


def test_worker_refreshes_tracked_pull_request_status(monkeypatch):
    from app.models import User, TrackedPR
    from app import worker

    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)

    def handler(request):
        assert request.url.path == "/repos/acme/demo/pulls/42"
        return httpx.Response(
            200,
            json={"number": 42, "title": "Fix parser", "state": "closed", "merged": True},
            request=request,
        )

    real_client = httpx.Client
    monkeypatch.setattr(
        worker.httpx,
        "Client",
        lambda **kwargs: real_client(transport=httpx.MockTransport(handler), **kwargs),
    )
    try:
        with Session() as db:
            user = User(github_id=123, login="contributor")
            db.add(user)
            db.flush()
            db.add(
                TrackedPR(
                    user_id=user.id,
                    url="https://github.com/acme/demo/pull/42",
                    repository="acme/demo",
                    number=42,
                    status="open",
                )
            )
            db.commit()
            assert worker.refresh_tracked_prs(db) == 1
            row = db.query(TrackedPR).one()
            assert row.status == "merged" and row.title == "Fix parser"
    finally:
        engine.dispose()
