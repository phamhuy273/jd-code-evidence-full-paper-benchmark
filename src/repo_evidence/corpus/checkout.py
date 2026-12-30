"""Download the selected repositories at their pinned commits.

Run with python -m repo_evidence.corpus.checkout SELECTED.csv. Existing checkouts are kept.
"""

import argparse
import csv
from pathlib import Path
import re
import subprocess


def checkout(repository, commit, root, host="https://github.com/"):
    if not re.fullmatch(r"[\w-]+/(?!\.\.?$)[\w.-]+", repository) or not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError(f"Invalid repository or commit: {repository} {commit}")
    target = root / repository.replace("/", "__")

    def git(*arguments):
        return subprocess.run(["git", "-C", str(target), *arguments], check=True, capture_output=True, text=True)

    if not (target / ".git").exists():
        target.mkdir(parents=True, exist_ok=True)
        git("init", "-q")
    try:
        git("cat-file", "-e", commit + "^{commit}")
    except subprocess.CalledProcessError:
        git("fetch", "-q", "--depth=1", host + repository, commit)
    # Files stay in Git: the runner reads the commit, so nothing from the repository is unpacked or run.
    git("update-ref", "refs/heads/pinned", commit)
    return target


def main():
    parser = argparse.ArgumentParser(description="Download selected repositories at pinned commits.")
    parser.add_argument("selected", type=Path, help="CSV with the columns repository and commit")
    parser.add_argument("--root", type=Path, default=Path("data/03-raw"))
    args = parser.parse_args()
    with args.selected.open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    failed = 0
    for row in rows:
        try:
            print(checkout(row["repository"], row["commit"], args.root), flush=True)
        except subprocess.CalledProcessError as error:
            failed += 1
            print(f"FAILED {row['repository']}: {error.stderr.strip()[:300]}", flush=True)
    raise SystemExit(f"{failed} of {len(rows)} repositories failed" if failed else None)


if __name__ == "__main__":
    main()
