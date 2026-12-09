# Debugging and Code Review Effort in AI Agent Pull Requests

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
