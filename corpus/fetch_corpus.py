"""Download the corpus candidates listed in candidates.csv into raw/.

Each file is fetched by its Git blob SHA through the GitHub API, so the bytes are exactly the ones
that were analysed, even if the file has changed or moved since. Files are saved as
raw/<blob_sha><extension>.

The GitHub API allows 60 unauthenticated requests per hour. Set the environment variable
GITHUB_TOKEN to a personal access token (no scopes needed for public repositories) to fetch the
whole list in one run. Files already present are skipped, so the script can be run again.

Usage: python fetch_corpus.py
"""
import csv
import os
import sys
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(HERE, "raw")


def fetch(repo, sha):
    req = urllib.request.Request(
        "https://api.github.com/repos/%s/git/blobs/%s" % (repo, sha),
        headers={"Accept": "application/vnd.github.raw", "User-Agent": "arazzo-notation-corpus"})
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def main():
    os.makedirs(RAW, exist_ok=True)
    rows = list(csv.DictReader(open(os.path.join(HERE, "candidates.csv"), encoding="utf-8")))
    done = failed = skipped = 0
    for row in rows:
        ext = os.path.splitext(row["path"])[1] or ".yaml"
        target = os.path.join(RAW, row["blob_sha"] + ext)
        if os.path.exists(target):
            skipped += 1
            continue
        try:
            data = fetch(row["repository"], row["blob_sha"])
        except urllib.error.HTTPError as e:
            failed += 1
            print("failed %s %s: HTTP %s" % (row["repository"], row["path"], e.code), file=sys.stderr)
            if e.code in (403, 429):
                print("rate limit reached; set GITHUB_TOKEN or wait and run again", file=sys.stderr)
                break
            continue
        with open(target, "wb") as f:
            f.write(data)
        done += 1
    print("downloaded %d, already present %d, failed %d" % (done, skipped, failed))


if __name__ == "__main__":
    main()
