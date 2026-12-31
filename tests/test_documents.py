from app.services.documents import split_markdown


def test_markdown_chunker_keeps_heading_and_content():
    chunks = split_markdown("# Setup\nInstall the project.\n## Tests\nRun pytest.")
    assert chunks == [("Setup", "Install the project."), ("Tests", "Run pytest.")]


def test_markdown_chunker_splits_long_sections():
    chunks = split_markdown("# Long\n" + ("line content\n" * 120), max_chars=120)
    assert len(chunks) > 1
    assert all(len(body) <= 120 for _, body in chunks)


def test_brief_retrieval_is_repository_scoped_and_includes_ai_policy():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool
    from app.db import Base
    from app.models import Repository, Issue, Document, Chunk
    from app.services.briefs import build_brief

    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    try:
        with Session() as db:
            first = Repository(
                owner="acme", name="one", html_url="https://github.com/acme/one", language="Python"
            )
            second = Repository(
                owner="acme", name="two", html_url="https://github.com/acme/two", language="Rust"
            )
            db.add_all([first, second])
            db.flush()
            issue = Issue(
                repository_id=first.id,
                number=1,
                title="Improve parser",
                body="The parser should handle edge cases",
                html_url="https://github.com/acme/one/issues/1",
                state="open",
                labels=[],
                comments=0,
                content_hash="issue-v1",
            )
            policy = Document(
                repository_id=first.id,
                path="AI_POLICY.md",
                doc_type="ai_policy",
                content_hash="p1",
                source_url="https://github.com/acme/one/blob/main/AI_POLICY.md",
            )
            other = Document(
                repository_id=second.id,
                path="AI_POLICY.md",
                doc_type="ai_policy",
                content_hash="p2",
                source_url="https://github.com/acme/two/blob/main/AI_POLICY.md",
            )
            db.add_all([issue, policy, other])
            db.flush()
            db.add_all(
                [
                    Chunk(
                        document_id=policy.id,
                        heading="AI policy",
                        content="Contributors must disclose generated code.",
                        source_url=policy.source_url,
                    ),
                    Chunk(
                        document_id=other.id,
                        heading="Private other repo policy",
                        content="Never use code assistants.",
                        source_url=other.source_url,
                    ),
                ]
            )
            db.commit()
            brief = build_brief(db, issue.id)
            assert brief["ai_policy"]["status"] == "found"
            assert all("acme/one" in source["url"] for source in brief["citations"])
            assert not any("acme/two" in source["url"] for source in brief["citations"])
            assert brief["claim_citations"][0]["source_ids"] == ["ISSUE"]
    finally:
        engine.dispose()
