"""Step 0: download the two AIDev tables we need from Hugging Face into data/aidev/."""
import shutil

from huggingface_hub import hf_hub_download, list_repo_files

from common import DATA

REPO = "hao-li/AIDev"
WANTED = ["pull_request.parquet", "repository.parquet"]

dest = DATA / "aidev"
dest.mkdir(parents=True, exist_ok=True)
files = list_repo_files(REPO, repo_type="dataset")

for name in WANTED:
    if (dest / name).exists():
        print(f"already have {name}")
        continue
    # exact file name match (so all_pull_request.parquet is NOT picked); shortest path wins
    matches = sorted((f for f in files if f.split("/")[-1] == name), key=len)
    if not matches:
        raise SystemExit(f"Could not find {name} in {REPO}. Files there:\n" + "\n".join(files))
    print(f"downloading {matches[0]} ...")
    path = hf_hub_download(REPO, matches[0], repo_type="dataset")
    shutil.copy(path, dest / name)

print("AIDev files ready in", dest)
