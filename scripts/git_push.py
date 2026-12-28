#!/usr/bin/env python3
"""Push this repo to GitHub using the PAT from .env — then SANITIZE.

Safety properties:
  - the PAT is read from .env only (never chat, never args)
  - the token-bearing remote URL exists ONLY during the push; the remote is
    removed afterwards so no credential lingers in .git/config
  - the token is never printed (masked in summaries)
  - .env and data/ are gitignored — nothing secret can be committed

Usage:
  python scripts/git_push.py            # commit pending changes (if any) + push
  python scripts/git_push.py --message "..."
  python scripts/git_push.py --no-commit   # push existing HEAD only
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, ROOT)

import requests

from src.config import load_config


def sh(cmd: list, check: bool = True) -> str:
    r = subprocess.run(cmd, capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"{' '.join(cmd[:3])}… failed: {r.stderr.strip()[:300]}")
    return (r.stdout + r.stderr).strip()


def mask(s: str) -> str:
    return (s[:4] + "…" + s[-4:]) if len(s) > 10 else "…"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--message", default=None, help="commit message")
    ap.add_argument("--no-commit", action="store_true",
                    help="push HEAD without committing pending changes")
    args = ap.parse_args()

    cfg = load_config()
    pat = (cfg.secrets.get("GITHUB_PAT") or "").strip()
    repo = (cfg.secrets.get("GITHUB_REPO") or "").strip()
    if not pat or not repo:
        sys.exit("✖ GITHUB_PAT / GITHUB_REPO missing — save them on the "
                 "dashboard 🔑 keys page first")

    # preflight: token + push permission
    h = {"Authorization": f"Bearer {pat}",
         "Accept": "application/vnd.github+json"}
    r = requests.get(f"https://api.github.com/repos/{repo}", headers=h, timeout=12)
    if r.status_code == 404:
        sys.exit(f"✖ repo {repo} not found — create it on github.com first")
    if r.status_code != 200 or not (r.json().get("permissions") or {}).get("push"):
        sys.exit(f"✖ token cannot push to {repo} (HTTP {r.status_code}) — "
                 "fine-grained token needs Contents read/write")
    is_private = bool((r.json() or {}).get("private"))

    # git identity (repo-local only, set once if missing)
    if not sh(["git", "config", "user.email"], check=False):
        sh(["git", "config", "user.email", "memebot@local"])
        sh(["git", "config", "user.name", "memecoin-bot"])

    if not args.no_commit:
        pending = sh(["git", "status", "--porcelain"])
        if pending:
            msg = args.message or f"memecoin-bot update {time_utc()}"
            sh(["git", "add", "-A"])
            sh(["git", "commit", "-m", msg])
            print(f"✔ committed {len(pending.splitlines())} files: {msg}")
        else:
            print("· nothing new to commit")

    sh(["git", "remote", "remove", "origin"], check=False)  # start clean
    try:
        # token-bearing remote exists ONLY for these two commands
        sh(["git", "remote", "add", "origin",
            f"https://x-access-token:{pat}@github.com/{repo}.git"])
        sh(["git", "push", "-u", "origin", "HEAD", "--quiet"])
    finally:
        # SANITIZE: remove the credential from git config no matter what
        sh(["git", "remote", "remove", "origin"], check=False)

    print(f"✔ pushed to {repo} ({'private' if is_private else 'PUBLIC'}) "
          f"branch {sh(['git', 'rev-parse', '--abbrev-ref', 'HEAD'])}")
    print("✔ sanitized: token-bearing remote removed; token lives only in "
          f".env ({mask(pat)}) and was never printed")


def time_utc() -> str:
    import time
    return time.strftime("%Y-%m-%d %H:%M", time.gmtime())


if __name__ == "__main__":
    main()
