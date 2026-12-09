"""Step 2: for each candidate repo, collect human PRs from the same time window, then
pull reviews, commits, files and (for merged PRs) 30-day file history for BOTH groups.

Needs GITHUB_TOKEN in the environment (a classic token with public_repo read is enough).
Everything is cached under data/gh_cache, so you can stop and rerun.
"""
import random
from datetime import timedelta

import pandas as pd

from common import (AGENT_BRANCH_PREFIXES, DATA, MAX_AGENT_PER_REPO, MAX_FILES_FOR_RQ3,
                    MAX_HUMAN_PER_REPO, MAX_PAIRS_PER_REPO, MIN_HUMAN_PRS, N_REPOS, size_bin, REWORK_WINDOW_DAYS, SEED, gh, gh_all, is_bot)

API = "https://api.github.com"
cand = pd.read_csv(DATA / "candidate_repos.csv")
agent = pd.read_parquet(DATA / "agent_prs.parquet")
agent_numbers = agent.groupby("repo_id")["number"].apply(set).to_dict()


def human_prs_for(repo, repo_id, start, end):
    """Closed, non-draft PRs created in [start, end] (same window as the agent PRs) that are
    not in AIDev's agent list and not opened by bots. Uses GitHub search, which can filter by
    date directly (search returns at most 1,000 results; we take the newest in the window).
    The agent-branch-prefix filter is applied later, once each PR's branch is known."""
    q = (f"repo:{repo} is:pr is:closed draft:false "
         f"created:{start.date().isoformat()}..{end.date().isoformat()}")
    rows = []
    for page in range(1, 11):
        res = gh(f"{API}/search/issues",
                 {"q": q, "sort": "created", "order": "desc", "per_page": 100, "page": page})
        items = (res or {}).get("items", [])
        for p in items:
            if p["number"] in agent_numbers.get(repo_id, set()):
                continue
            user = p.get("user") or {}
            if is_bot(user.get("login")) or user.get("type") != "User":
                continue
            rows.append({"repo": repo, "repo_id": repo_id, "number": p["number"],
                         "author": user.get("login"), "created_at": p["created_at"],
                         "merged_at": (p.get("pull_request") or {}).get("merged_at"),
                         "group": "human"})
        if len(items) < 100:
            break
    return rows


def pr_details(repo, number, author, merged_at, default_branch):
    base = f"{API}/repos/{repo}/pulls/{number}"
    pr = gh(base) or {}
    reviews = [r for r in gh_all(f"{base}/reviews")
               if r.get("user") and r["user"]["login"] != author and r.get("submitted_at")]
    review_comments = [c for c in gh_all(f"{base}/comments")
                       if c.get("user") and c["user"]["login"] != author]
    commits = gh_all(f"{base}/commits")
    files = gh_all(f"{base}/files", max_pages=30)

    first_review = min((pd.Timestamp(r["submitted_at"]) for r in reviews), default=None)
    post = [c for c in commits if first_review is not None
            and pd.Timestamp(c["commit"]["committer"]["date"]) > first_review]
    post_lines = 0
    for c in post:  # one call per post-review commit, to get its size
        d = gh(f"{API}/repos/{repo}/commits/{c['sha']}") or {}
        post_lines += d.get("stats", {}).get("total", 0)

    rec = {
        "additions": pr.get("additions"), "deletions": pr.get("deletions"),
        "changed_files": pr.get("changed_files"),
        "n_reviews": len(reviews),
        "n_review_rounds": len({r["submitted_at"][:16] for r in reviews}),  # dedupe same-minute reviews
        "n_changes_requested": sum(r["state"] == "CHANGES_REQUESTED" for r in reviews),
        "n_review_comments": len(review_comments),
        "n_commits": len(commits),
        "first_review_at": first_review,
        "post_review_commits": len(post),
        "post_review_lines": post_lines,
        "files_touched_30d": None, "files_considered_30d": None,
    }

    # RQ3: was any file of a merged PR changed again on the default branch within 30 days?
    if merged_at and 0 < len(files) <= MAX_FILES_FOR_RQ3:
        m = pd.Timestamp(merged_at)
        own = {c["sha"] for c in commits} | {pr.get("merge_commit_sha")}
        touched = 0
        for f in files:
            hist = gh_all(f"{API}/repos/{repo}/commits",
                          {"path": f["filename"], "sha": default_branch,
                           "since": (m + timedelta(seconds=1)).isoformat(),
                           "until": (m + timedelta(days=REWORK_WINDOW_DAYS)).isoformat()},
                          max_pages=2)
            if any(h["sha"] not in own for h in hist):
                touched += 1
        rec["files_touched_30d"] = touched
        rec["files_considered_30d"] = len(files)
    return rec


rnd = random.Random(SEED)
selected, all_rows, sampled_meta = [], [], []
for _, r in cand.iterrows():
    if len(selected) >= N_REPOS:
        break
    repo = r.full_name
    meta = gh(f"{API}/repos/{repo}")
    if not meta or meta.get("archived"):
        continue
    start, end = pd.Timestamp(r["first"]), pd.Timestamp(r["last"])
    humans = human_prs_for(repo, r.repo_id, start, end)
    print(f"{repo}: {r.agent_prs} agent, {len(humans)} human")
    if len(humans) < MIN_HUMAN_PRS:
        continue
    selected.append({"repo": repo, "agent_prs": r.agent_prs, "human_prs": len(humans),
                     "stars": meta.get("stargazers_count"), "language": meta.get("language")})
    ag = agent[agent.repo_id == r.repo_id]
    ag = ag.sample(n=min(MAX_AGENT_PER_REPO, len(ag)), random_state=SEED)
    humans = rnd.sample(humans, min(MAX_HUMAN_PER_REPO, len(humans)))
    rows = humans + [{"repo": repo, "repo_id": r.repo_id, "number": a.number,
                      "author": (a.user if isinstance(a.user, str) else None),
                      "created_at": a.created_at.isoformat(),
                      "merged_at": None if pd.isna(a.merged_at) else str(a.merged_at),
                      "group": "agent", "agent": a.agent} for a in ag.itertuples()]

    # Phase A: get PR sizes
    print(f"  [{len(selected)}/{N_REPOS}] {repo}: getting size of {len(rows)} sampled PRs ...", flush=True)
    for row in rows:
        pr = gh(f"{API}/repos/{repo}/pulls/{row['number']}") or {}
        row["author"] = row["author"] or (pr.get("user") or {}).get("login")
        # use GitHub dates for both groups
        head = ((pr.get("head") or {}).get("ref") or "").lower()
        if row["group"] == "human" and head.startswith(AGENT_BRANCH_PREFIXES):
            row["bin"] = None          # agent PR that AIDev missed: drop it from the human group
            continue
        if pr.get("created_at"):
            row["created_at"] = pr["created_at"]
            row["merged_at"] = pr.get("merged_at")
        lines = (pr.get("additions") or 0) + (pr.get("deletions") or 0)
        files = pr.get("changed_files") or 0
        row["bin"] = size_bin(lines, files) if files else None
        sampled_meta.append({k: row[k] for k in ("repo", "number", "group")})

    # Phase B: 1:1 match agent and human PRs in the same size bin
    pairs = []
    for b in {row["bin"] for row in rows if row["bin"] is not None}:
        a_b = [x for x in rows if x["bin"] == b and x["group"] == "agent"]
        h_b = [x for x in rows if x["bin"] == b and x["group"] == "human"]
        rnd.shuffle(a_b); rnd.shuffle(h_b)
        pairs += list(zip(a_b, h_b))
    rnd.shuffle(pairs)
    pairs = pairs[:MAX_PAIRS_PER_REPO]

    # Phase C: full history for matched PRs
    todo = [x for p in pairs for x in p]
    print(f"    {len(pairs)} matched pairs -> collecting full history for {len(todo)} PRs", flush=True)
    for i, row in enumerate(todo, 1):
        if i % 20 == 0:
            print(f"    {i}/{len(todo)} PRs done", flush=True)
        row.update(pr_details(repo, row["number"], row["author"], row["merged_at"],
                              meta["default_branch"]))
        all_rows.append({k: v for k, v in row.items() if k != "bin"})

pd.DataFrame(selected).to_csv(DATA / "selected_repos.csv", index=False)
pd.DataFrame(all_rows).to_parquet(DATA / "pr_metrics_raw.parquet")
pd.DataFrame(sampled_meta).to_csv(DATA / "sampled_prs.csv", index=False)
print(f"done: {len(selected)} repos, {len(all_rows)} PRs")