"""Shared helpers: cached GitHub REST API access and config."""
import hashlib
import json
import os
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CACHE = DATA / "gh_cache"
OUT = ROOT / "output"
for d in (DATA, CACHE, OUT):
    d.mkdir(parents=True, exist_ok=True)

# ---- study parameters (report all of these in the Methodology section) ----
MIN_AGENT_PRS = 30        # closed agent PRs a repo needs to be eligible
MIN_HUMAN_PRS = 30        # closed human PRs in the same window
N_REPOS = 20              # instructor: 20-30
MAX_AGENT_PER_REPO = 80   # random sample of closed agent PRs per repo (size lookup only: 1 API call each)
MAX_HUMAN_PER_REPO = 160  # random sample of human PRs per repo (more humans -> more size matches)
MAX_PAIRS_PER_REPO = 40   # matched pairs per repo that get the full (expensive) history collected
REWORK_WINDOW_DAYS = 30   # RQ3
MAX_FILES_FOR_RQ3 = 20    # skip file-history lookups for huge PRs (report this)
SEED = 42

# size bins for matching (lines = additions + deletions; files = changed files)
LINE_BINS = [-1, 10, 50, 200, 1000, float("inf")]
FILE_BINS = [-1, 1, 3, 10, float("inf")]


def size_bin(lines, files):
    lb = next(i for i in range(len(LINE_BINS) - 1) if LINE_BINS[i] < lines <= LINE_BINS[i + 1])
    fb = next(i for i in range(len(FILE_BINS) - 1) if FILE_BINS[i] < files <= FILE_BINS[i + 1])
    return lb, fb

# Branch prefixes / logins that mark a PR as agent- or bot-made. Human PRs that match are dropped.
AGENT_BRANCH_PREFIXES = ("copilot/", "codex/", "cursor/", "devin/", "claude/")
BOT_LOGIN_HINTS = ("[bot]", "dependabot", "renovate", "github-actions", "copilot", "devin-ai")

TOKEN = os.environ.get("GITHUB_TOKEN")
SESSION = requests.Session()
SESSION.headers.update({"Accept": "application/vnd.github+json",
                        "X-GitHub-Api-Version": "2022-11-28"})
if TOKEN:
    SESSION.headers["Authorization"] = f"Bearer {TOKEN}"


def gh(url, params=None):
    """GET one GitHub API page, cached on disk so reruns are free and reproducible."""
    key = hashlib.sha1((url + json.dumps(params or {}, sort_keys=True)).encode()).hexdigest()
    f = CACHE / f"{key}.json"
    if f.exists():
        return json.loads(f.read_text())
    tries = 0
    while True:
        try:
            r = SESSION.get(url, params=params, timeout=60)
        except requests.RequestException as e:       # network hiccup: wait and retry
            tries += 1
            if tries > 8:
                raise
            print(f"network error ({e.__class__.__name__}), retrying in 30s ...", flush=True)
            time.sleep(30)
            continue
        limited = r.status_code in (403, 429) and (
            r.headers.get("X-RateLimit-Remaining") == "0" or "Retry-After" in r.headers)
        if limited:
            if "Retry-After" in r.headers:
                wait = int(r.headers["Retry-After"]) + 2
            else:
                wait = int(r.headers.get("X-RateLimit-Reset", time.time() + 60)) - time.time() + 5
            print(f"GitHub rate limit reached, waiting {wait/60:.1f} min (this is normal) ...", flush=True)
            time.sleep(max(wait, 5))
            continue
        if r.status_code >= 500:                     # GitHub server hiccup: retry, then give up on this one request
            tries += 1
            if tries <= 4:
                print(f"GitHub server error {r.status_code}, retrying in 30s ...", flush=True)
                time.sleep(30)
                continue
            print(f"GitHub kept failing ({r.status_code}) for {url}; skipping it", flush=True)
            return None
        if r.status_code in (404, 409, 422, 451):     # missing / empty / blocked: record as empty
            data = None
        else:
            r.raise_for_status()
            data = r.json()
        f.write_text(json.dumps(data))
        return data


def gh_all(url, params=None, max_pages=50):
    """Follow pagination (per_page=100)."""
    params = dict(params or {}, per_page=100)
    out = []
    for page in range(1, max_pages + 1):
        batch = gh(url, dict(params, page=page))
        if not batch:
            break
        out.extend(batch)
        if len(batch) < 100:
            break
    return out


def is_bot(login):
    login = (login or "").lower()
    return any(h in login for h in BOT_LOGIN_HINTS)