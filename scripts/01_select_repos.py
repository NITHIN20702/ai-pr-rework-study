"""Step 1: find repos in the AIDev curated subset with enough closed agent PRs.

Download pull_request.parquet and repository.parquet from
https://huggingface.co/datasets/hao-li/AIDev (or Zenodo 10.5281/zenodo.16899501)
into data/aidev/ first. Check column names against data_table.md on the dataset page.
"""
import pandas as pd

from common import DATA, MIN_AGENT_PRS

AIDEV = DATA / "aidev"
prs = pd.read_parquet(AIDEV / "pull_request.parquet")
repos = pd.read_parquet(AIDEV / "repository.parquet")

prs["created_at"] = pd.to_datetime(prs["created_at"], utc=True)
prs = prs[prs["state"] == "closed"]  # merged or rejected; open PRs have no outcome yet

counts = (prs.groupby("repo_id")
             .agg(agent_prs=("id", "size"),
                  merged=("merged_at", lambda s: s.notna().sum()),
                  first=("created_at", "min"),
                  last=("created_at", "max"),
                  agents=("agent", lambda s: ",".join(sorted(s.unique()))))
             .reset_index())
counts = counts.merge(repos[["id", "full_name", "language", "stars"]],
                      left_on="repo_id", right_on="id", how="left")
cand = counts[(counts.agent_prs >= MIN_AGENT_PRS) & (counts.merged >= 10)]
cand = cand.sort_values("agent_prs", ascending=False)

cand.to_csv(DATA / "candidate_repos.csv", index=False)
prs[prs.repo_id.isin(cand.repo_id)].to_parquet(DATA / "agent_prs.parquet")
print(f"{len(cand)} candidate repos; {cand.agent_prs.sum()} closed agent PRs")
print(cand.head(40).to_string())
