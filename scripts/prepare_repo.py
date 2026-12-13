#!/usr/bin/env python3
"""Prepare the Taraz repository for a first GitHub push — safely.

Why this exists
---------------
`git add .` in a project like this one stages the SQLite database, session keys,
SSH tunnel keys and logs. On a public repo that is permanent: history cannot be
un-published. This script makes the safe path the easy path.

What it does
------------
1. Verifies that no secret/data path is tracked (mirror of the CI check).
2. Prints a summary of exactly what would be committed.
3. Optionally creates the first commit and prints the ready-to-paste push block.

It never talks to the network and never pushes anything on its own.

Usage
-----
    python3 scripts/prepare_repo.py              # check only (safe)
    python3 scripts/prepare_repo.py --commit     # check + create the commit
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Directories that are entirely local (never tracked).
FORBIDDEN_DIRS = ("runtime/", "logs/", "tools/")

# Individual files that must never be tracked. `database/README.md` and the
# SQL migrations ARE part of the source and are deliberately allowed.
FORBIDDEN_FILES = (
    "config/secret.toml",
    "config/taraz.toml",
)
FORBIDDEN_SUFFIXES = (".db", ".db-wal", ".db-shm", ".sqlite", ".sqlite3",
                      ".key", ".pem", ".zip")


def is_forbidden(path: str) -> bool:
    if path.startswith(FORBIDDEN_DIRS):
        return True
    if path in FORBIDDEN_FILES:
        return True
    if path.endswith(FORBIDDEN_SUFFIXES):
        return True
    # A local database file anywhere, but not the schema/migrations.
    if "/database/" in f"/{path}" and path.endswith(".db"):
        return True
    return False


def git(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, text=True, check=check
    )


def fail(msg: str) -> None:
    print(f"\n[STOP] {msg}\n")
    sys.exit(1)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--commit", action="store_true", help="create the initial commit")
    ap.add_argument("-m", "--message", default="Initial commit: Taraz — Persian Telegram Mini App")
    args = ap.parse_args()

    print("=" * 62)
    print("  Taraz — repository readiness check")
    print("=" * 62)

    if not (ROOT / ".git").exists():
        git("init", "-q")
        print("\n[1/4] git repository initialised.")

    # ---------------------------------------------------------- sensitive paths
    print("\n[2/4] Scanning tracked files for secrets and local data ...")
    tracked = git("ls-files").stdout.splitlines()
    if not tracked:
        git("add", "-A")
        tracked = git("ls-files").stdout.splitlines()

    problems = [p for p in tracked if is_forbidden(p)]
    if problems:
        print("\n  These paths must NOT be in the repository:")
        for p in problems:
            print(f"    - {p}")
        print("\n  Fix with:  git rm -r --cached <path>")
        fail("sensitive paths are staged")
    print(f"  OK — {len(tracked)} files tracked, none sensitive.")

    # --------------------------------------------------------------- size check
    print("\n[3/4] Repository size ...")
    total = 0
    biggest: list[tuple[int, str]] = []
    for rel in tracked:
        f = ROOT / rel
        if f.is_file():
            size = f.stat().st_size
            total += size
            biggest.append((size, rel))
    biggest.sort(reverse=True)
    print(f"  Total: {total / 1024 / 1024:.2f} MB across {len(tracked)} files")
    print("  Largest files:")
    for size, rel in biggest[:5]:
        print(f"    {size / 1024:>7.0f} KB  {rel}")
    if total > 50 * 1024 * 1024:
        print("\n  ! Warning: over 50 MB. GitHub rejects files above 100 MB and")
        print("    warns above 50 MB for the whole repository.")

    # ------------------------------------------------------------- what's inside
    print("\n[4/4] What this commit contains ...")
    groups = {
        "Python app": [p for p in tracked if p.startswith("app/")],
        "Frontend": [p for p in tracked if p.startswith("frontend/")],
        "Tests": [p for p in tracked if p.startswith("tests/")],
        "Docs": [p for p in tracked if p.startswith("docs/") or p.endswith(".md")],
        "Portfolio": [p for p in tracked if p.startswith("portfolio/")],
        "CI": [p for p in tracked if p.startswith(".github/")],
        "Scripts/Config": [p for p in tracked if p.startswith(("scripts/", "config/"))],
    }
    for name, files in groups.items():
        print(f"  {name:<16} {len(files):>3} files")

    if args.commit:
        if git("rev-parse", "--verify", "HEAD", check=False).returncode == 0:
            fail("this repository already has commits; make a new commit normally")
        git("commit", "-q", "-m", args.message)
        print(f"\n  Commit created: {args.message}")

    # ------------------------------------------------------------------ next step
    print("\n" + "=" * 62)
    print("  Next: create an EMPTY repository on GitHub, then run")
    print("=" * 62)
    print("""
  git remote add origin https://github.com/<username>/<repo>.git
  git branch -M main
  git push -u origin main
""")
    print("  Replace <username> and <repo>. Do not initialise the GitHub repo")
    print("  with a README — it would collide with this one.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
