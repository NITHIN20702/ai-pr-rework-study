"""Step 3: size-match agent and human PRs within each repo, run the tests, write
LaTeX-ready tables and figures into output/.
"""
import numpy as np
import pandas as pd
from scipy import stats

from common import DATA, FILE_BINS, LINE_BINS, OUT, SEED

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)

df = pd.read_parquet(DATA / "pr_metrics_raw.parquet")
for c in ("created_at", "merged_at", "first_review_at"):
    df[c] = pd.to_datetime(df[c], utc=True, errors="coerce", format="mixed")
df["lines"] = df["additions"].fillna(0) + df["deletions"].fillna(0)
df["hours_to_merge"] = (df["merged_at"] - df["created_at"]).dt.total_seconds() / 3600
df["any_post_review"] = (df["post_review_commits"] > 0).astype(int)
df["touched_30d_any"] = (df["files_touched_30d"] > 0).astype(float)
df.loc[df["files_touched_30d"].isna(), "touched_30d_any"] = np.nan

# unmatched medians, for the Discussion ("did matching change the picture?")
print("UNMATCHED medians:")
print(df.groupby("group")[["lines", "changed_files", "hours_to_merge", "n_review_rounds",
                           "post_review_commits"]].median(), "\n")

# ---- coarsened exact matching: same repo + same size bin, 1:1 without replacement ----
df["lbin"] = pd.cut(df["lines"], LINE_BINS, labels=False)
df["fbin"] = pd.cut(df["changed_files"], FILE_BINS, labels=False)

rng = np.random.default_rng(SEED)
pairs = []
for _, g in df.groupby(["repo", "lbin", "fbin"]):
    a = g[g.group == "agent"].sample(frac=1, random_state=int(rng.integers(10**9)))
    h = g[g.group == "human"].sample(frac=1, random_state=int(rng.integers(10**9)))
    k = min(len(a), len(h))
    for i in range(k):
        pairs.append((a.index[i], h.index[i]))
m = df.loc[[i for p in pairs for i in p]].copy()
m["pair"] = np.repeat(np.arange(len(pairs)), 2)
m.to_csv(OUT / "matched_prs.csv", index=False)

sampled = pd.read_csv(DATA / "sampled_prs.csv") if (DATA / "sampled_prs.csv").exists() else df
funnel = pd.DataFrame({
    "step": ["randomly sampled PRs in selected repos", "after size matching"],
    "agent": [(sampled.group == "agent").sum(), (m.group == "agent").sum()],
    "human": [(sampled.group == "human").sum(), (m.group == "human").sum()]})
funnel.to_csv(OUT / "sample_funnel.csv", index=False)
print(funnel, "\n")
print("balance (median lines / files):")
print(m.groupby("group")[["lines", "changed_files"]].median(), "\n")


def cliffs_delta(x, y):
    x, y = np.asarray(x), np.asarray(y)
    if len(x) == 0 or len(y) == 0:
        return np.nan
    gt = (x[:, None] > y[None, :]).sum()
    lt = (x[:, None] < y[None, :]).sum()
    return (gt - lt) / (len(x) * len(y))


def holm(p):
    p = np.asarray(p, float)
    order = np.argsort(p)
    adj = np.empty_like(p)
    running = 0
    for rank, i in enumerate(order):
        running = max(running, (len(p) - rank) * p[i])
        adj[i] = min(1, running)
    return adj


rows = []
continuous = {
    "RQ1": ["hours_to_merge"],
    "RQ2": ["n_review_rounds", "n_review_comments", "post_review_commits", "post_review_lines"],
}
merged = m[m.merged_at.notna()]
reviewed = m[m.first_review_at.notna()]
for rq, cols in continuous.items():
    for c in cols:
        # RQ2 rework only makes sense for PRs that received a review
        src = merged if c == "hours_to_merge" else (reviewed if rq == "RQ2" else m)
        a = src.loc[src.group == "agent", c].dropna()
        h = src.loc[src.group == "human", c].dropna()
        p = stats.mannwhitneyu(a, h, alternative="two-sided").pvalue if len(a) and len(h) else np.nan
        rows.append({"rq": rq, "metric": c, "n_agent": len(a), "n_human": len(h),
                     "median_agent": a.median(), "median_human": h.median(),
                     "test": "Mann-Whitney U", "p": p, "effect": cliffs_delta(a, h)})

# proportions: chi-squared, effect = difference in proportions
for rq, c, src in [("RQ2", "any_post_review", reviewed),
                   ("RQ3", "touched_30d_any", merged)]:
    s = src.dropna(subset=[c])
    tab = pd.crosstab(s.group, s[c])
    p = stats.chi2_contingency(tab).pvalue if tab.shape == (2, 2) else np.nan
    pa = s.loc[s.group == "agent", c].mean()
    ph = s.loc[s.group == "human", c].mean()
    rows.append({"rq": rq, "metric": c, "n_agent": (s.group == "agent").sum(),
                 "n_human": (s.group == "human").sum(), "median_agent": pa,
                 "median_human": ph, "test": "chi-squared", "p": p, "effect": pa - ph})

res = pd.DataFrame(rows)
res["p_holm"] = holm(res["p"].fillna(1))
res.to_csv(OUT / "results.csv", index=False)
print(res.to_string())

# RQ3 effort vs correctness: point-biserial correlation, per group
print("\nRQ3 correlation (post-review commits vs re-modified within 30 days):")
for grp in ("agent", "human"):
    s3 = merged[merged.group == grp].dropna(subset=["touched_30d_any"])
    if len(s3) > 2 and s3.touched_30d_any.nunique() == 2:
        r, p = stats.pointbiserialr(s3.touched_30d_any, s3.post_review_commits)
        print(f"  {grp}: r_pb = {r:.3f}, p = {p:.3g}, n = {len(s3)}")

# merge rate, useful context for RQ1
print("\nmerge rate:", m.groupby("group")["merged_at"].apply(lambda s: s.notna().mean()).to_dict())

# ---- extra facts for the paper ----
print("\nshare of matched PRs that received >=1 review:",
      m.groupby("group")["first_review_at"].apply(lambda s: round(s.notna().mean(), 3)).to_dict())
tab = pd.crosstab(m.group, m.first_review_at.notna())
if tab.shape == (2, 2):
    print("  chi-squared p =", round(stats.chi2_contingency(tab).pvalue, 4))
print("merged PRs skipped for RQ3 (>20 files):",
      merged.groupby("group")["files_touched_30d"].apply(lambda s: int(s.isna().sum())).to_dict())
print("\nmeans among reviewed PRs:")
print(reviewed.groupby("group")[["n_review_rounds", "n_review_comments",
                                 "post_review_commits", "post_review_lines"]].mean().round(2))
print("\nhours to merge (merged PRs), quartiles:")
print(merged.groupby("group")["hours_to_merge"].quantile([.25, .5, .75]).unstack().round(2))
print("\npairs per repo:")
print(m[m.group == "agent"].groupby("repo").size().sort_values(ascending=False).to_string())

# per-agent breakdown (only report agents with enough PRs, e.g. >= 30)
if "agent" in m:
    print("\nper agent (matched agent PRs):")
    print(m[m.group == "agent"].groupby("agent")[
        ["post_review_commits", "any_post_review", "touched_30d_any"]].agg(["count", "mean", "median"]))

with open(OUT / "results_table.tex", "w") as f:
    f.write(res[["metric", "median_agent", "median_human", "p_holm", "effect"]]
            .to_latex(index=False, float_format="%.3g"))

# ---- figure for RQ2 ----
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

fig, ax = plt.subplots(figsize=(3.4, 2.2))
cap = 10
for i, (grp, color) in enumerate([("human", "#7a7a7a"), ("agent", "#2b6cb0")]):
    v = reviewed.loc[reviewed.group == grp, "post_review_commits"].clip(upper=cap)
    counts = v.value_counts(normalize=True).sort_index()
    ax.bar(counts.index + (i - 0.5) * 0.4, counts.values, width=0.4, label=grp, color=color)
ax.set_xlabel(f"Commits after first review ({cap}+ grouped)")
ax.set_ylabel("Share of PRs")
ax.legend(frameon=False)
fig.tight_layout()
fig.savefig(OUT / "rq2_postreview_commits.pdf")
print("\nwrote output/results.csv, results_table.tex, rq2_postreview_commits.pdf")