"""Step 4: create a public GitHub repository and upload the replication package.

Uses the same GITHUB_TOKEN as the collection script (needs the public_repo scope).
Safe to run twice: files that already exist are updated.
"""
import base64
import getpass
import os
from pathlib import Path

import requests

REPO_NAME = "ai-pr-rework-study"
ROOT = Path(__file__).resolve().parent.parent
API = "https://api.github.com"

FILES = [
    "scripts/common.py", "scripts/00_download_aidev.py", "scripts/01_select_repos.py",
    "scripts/02_collect_github.py", "scripts/03_match_and_analyze.py",
    "scripts/04_publish_repo.py", "run_all.ps1",
    "output/results.csv", "output/sample_funnel.csv", "output/matched_prs.csv",
    "output/analysis_printout.txt", "output/rq2_postreview_commits.pdf",
    "data/selected_repos.csv",
]

README = """# Debugging and Code Review Effort in AI Agent Pull Requests

Replication package for the paper *Evaluating the Impact of Debugging and Code Review
on Developer Productivity When Using Generative AI Coding Assistants* (Nithin Iswar).

We compare 782 pull requests opened by AI coding agents (from the AIDev dataset) with
782 human pull requests of the same size from the same 20 GitHub repositories.

## Contents
- scripts/ - data collection and analysis (run in order 00 -> 03; run_all.ps1 runs everything on Windows)
- data/selected_repos.csv - the 20 repositories
- output/matched_prs.csv - per-PR metrics for all matched pull requests
- output/results.csv, output/analysis_printout.txt - statistical results
- output/rq2_postreview_commits.pdf - Figure 4

## Reproduce

    pip install pandas pyarrow scipy matplotlib requests huggingface_hub
    export GITHUB_TOKEN=...   # read-only public token
    cd scripts
    python 00_download_aidev.py && python 01_select_repos.py
    python 02_collect_github.py && python 03_match_and_analyze.py

Parameters (sample sizes, size bins, random seed 42) are in scripts/common.py.
"""

token = os.environ.get("GITHUB_TOKEN") or getpass.getpass("Paste your GitHub token (hidden): ").strip()
s = requests.Session()
s.headers.update({"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"})

user = s.get(f"{API}/user", timeout=30)
user.raise_for_status()
login = user.json()["login"]
print(f"Signed in as {login}")

r = s.post(f"{API}/user/repos", json={
    "name": REPO_NAME, "private": False,
    "description": "Replication package: debugging and review effort in AI agent vs human pull requests"},
    timeout=30)
if r.status_code == 201:
    print(f"Created repository {login}/{REPO_NAME}")
elif r.status_code == 422:
    print(f"Repository {login}/{REPO_NAME} already exists, updating files")
else:
    raise SystemExit(f"Could not create the repository ({r.status_code}): {r.text}\n"
                     "If it says 'Resource not accessible', the token needs the public_repo scope.")


def upload(path_in_repo, content_bytes):
    url = f"{API}/repos/{login}/{REPO_NAME}/contents/{path_in_repo}"
    existing = s.get(url, timeout=30)
    body = {"message": f"Add {path_in_repo}", "content": base64.b64encode(content_bytes).decode()}
    if existing.status_code == 200:
        body["sha"] = existing.json()["sha"]
    resp = s.put(url, json=body, timeout=120)
    resp.raise_for_status()
    print(f"  uploaded {path_in_repo}")


upload("README.md", README.encode())
for rel in FILES:
    f = ROOT / rel
    if f.exists():
        upload(rel, f.read_bytes())
    else:
        print(f"  (missing, skipped) {rel}")

url = f"https://github.com/{login}/{REPO_NAME}"
print(f"\nDONE: {url}")
print("Paste this into main.tex in place of \\todo{repository URL}:")
print(f"  \\url{{{url}}}")