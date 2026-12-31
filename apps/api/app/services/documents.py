import hashlib
import re
import os
import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..models import Repository, Document, Chunk

DOC_NAMES = [
    "README.md",
    "CONTRIBUTING.md",
    "CODE_OF_CONDUCT.md",
    "AI_POLICY.md",
    "AGENTS.md",
    ".github/CONTRIBUTING.md",
]


def split_markdown(text: str, max_chars: int = 1800) -> list[tuple[str, str]]:
    sections = []
    heading = "Project documentation"
    body = []
    for line in text.splitlines():
        if re.match(r"^#{1,6}\s+", line):
            if "\n".join(body).strip():
                sections.append((heading, "\n".join(body).strip()))
            heading = re.sub(r"^#{1,6}\s+", "", line).strip()
            body = []
        else:
            body.append(line)
    if "\n".join(body).strip():
        sections.append((heading, "\n".join(body).strip()))
    chunks = []
    for title, content in sections:
        while len(content) > max_chars:
            cut = content.rfind("\n", 0, max_chars)
            if cut < max_chars // 2:
                cut = max_chars
            chunks.append((title, content[:cut].strip()))
            content = content[cut:].strip()
        if content:
            chunks.append((title, content))
    return chunks


def sync_repository_docs(db: Session, owner: str, name: str) -> dict:
    repo = db.scalar(select(Repository).where(Repository.owner == owner, Repository.name == name))
    if not repo:
        raise ValueError("Repository must be ingested before its documents")
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "IssueScout/1.0"}
    if token := os.getenv("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {token}"
    with httpx.Client(timeout=20) as client:
        meta = client.get(f"https://api.github.com/repos/{owner}/{name}", headers=headers)
        meta.raise_for_status()
        branch = meta.json().get("default_branch", "main")
        tree = client.get(
            f"https://api.github.com/repos/{owner}/{name}/git/trees/{branch}",
            params={"recursive": 1},
            headers=headers,
        )
        tree.raise_for_status()
        paths = [
            x["path"]
            for x in tree.json().get("tree", [])
            if x.get("type") == "blob"
            and (
                x["path"] in DOC_NAMES
                or (x["path"].startswith("docs/") and x["path"].lower().endswith(".md"))
            )
        ][:40]
        count = 0
        for path in paths:
            raw = client.get(
                f"https://raw.githubusercontent.com/{owner}/{name}/{branch}/{path}", timeout=20
            )
            raw.raise_for_status()
            text = raw.text
            digest = hashlib.sha256(text.encode()).hexdigest()
            doc = db.scalar(
                select(Document).where(Document.repository_id == repo.id, Document.path == path)
            )
            if doc and doc.content_hash == digest:
                continue
            if doc:
                doc.chunks.clear()
            else:
                doc = Document(
                    repository_id=repo.id,
                    path=path,
                    content_hash=digest,
                    source_url=f"https://github.com/{owner}/{name}/blob/{branch}/{path}",
                    doc_type="ai_policy"
                    if "AI_POLICY" in path.upper()
                    else "contributing"
                    if "CONTRIBUTING" in path.upper()
                    else "readme"
                    if path == "README.md"
                    else "documentation",
                )
                db.add(doc)
                db.flush()
            doc.content_hash = digest
            doc.source_url = f"https://github.com/{owner}/{name}/blob/{branch}/{path}"
            for heading, content in split_markdown(text):
                db.add(
                    Chunk(
                        document_id=doc.id,
                        heading=heading,
                        content=content,
                        source_url=doc.source_url + "#" + heading.lower().replace(" ", "-"),
                    )
                )
            count += 1
        db.commit()
    return {"repository": f"{owner}/{name}", "documents_updated": count, "paths_found": len(paths)}
