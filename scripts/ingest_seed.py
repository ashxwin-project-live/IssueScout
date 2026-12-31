"""Ingest the configured seed repositories and their Markdown documentation."""

import json
import os
from pathlib import Path
import httpx

BASE = os.getenv("ISSUESCOUT_API", "http://localhost:8000")
KEY = os.getenv("ADMIN_API_KEY")
if not KEY:
    raise SystemExit("Set ADMIN_API_KEY in your environment before running this script")
repositories = json.loads(Path("repositories.json").read_text())
with httpx.Client(timeout=90, headers={"X-Admin-Key": KEY}) as client:
    for repository in repositories:
        owner, name = repository["owner"], repository["name"]
        for endpoint in (
            f"/api/v1/admin/repos/{owner}/{name}/sync",
            f"/api/v1/admin/repos/{owner}/{name}/documents/sync",
        ):
            response = client.post(BASE + endpoint)
            if response.is_error:
                print(f"FAILED {owner}/{name}: {response.status_code}")
                response.raise_for_status()
            print(json.dumps(response.json(), indent=2))
