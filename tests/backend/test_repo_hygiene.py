"""Guard the repository itself: nothing secret, nothing huge, CI present.

These tests exist because a single careless `git add .` on a public repo is
permanent. They run on every CI push, so a regression is caught before the
mistake reaches GitHub.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

# Paths that must never be tracked.
FORBIDDEN_DIR_PARTS = ("/runtime/", "/logs/", "/tools/", "/.git/")
FORBIDDEN_SUFFIXES = (".db", ".db-wal", ".db-shm", ".sqlite", ".sqlite3",
                      ".key", ".pem", ".zip")


def _walk_repo():
    """Every file in the project except ignored build/local directories."""
    skip = {".git", "__pycache__", ".pytest_cache", ".ruff_cache", ".venv",
            "node_modules", "runtime", "logs", "tools", ".mypy_cache"}
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(ROOT).as_posix()
        if any(f"/{s}/" in f"/{rel}" for s in skip):
            continue
        yield path, rel


def test_no_secret_or_data_files_are_tracked_by_git():
    """Real data and keys must never be *tracked*, even if they exist on disk.

    A developer machine legitimately holds database/taraz.db and session keys;
    the guarantee that matters for a public repo is that Git ignores them.
    """
    import subprocess

    git_dir = ROOT / ".git"
    if git_dir.exists():
        result = subprocess.run(
            ["git", "ls-files"], cwd=ROOT, capture_output=True, text=True
        )
        tracked = [line for line in result.stdout.splitlines() if line]
        if tracked:
            bad = [p for p in tracked if p.endswith(FORBIDDEN_SUFFIXES)]
            assert not bad, f"sensitive files ARE tracked by git: {bad}"
            return
    # No git index available: assert the ignore rules cover these patterns.
    gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
    for pattern in FORBIDDEN_SUFFIXES:
        assert pattern.lstrip("*") in gitignore, f"{pattern} not ignored"


def test_secret_configs_are_gitignored():
    gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
    for pattern in ("config/secret.toml", "config/taraz.toml", "runtime/",
                    "database/*.db", "logs/", "tools/"):
        assert pattern in gitignore, f"{pattern} is not ignored"


def test_no_token_literals_in_source():
    """A real bot token is 8-10 digits, colon, then 35 url-safe chars."""
    token_re = re.compile(r"\b\d{8,10}:[A-Za-z0-9_-]{35}\b")
    offenders = []
    for path, rel in _walk_repo():
        if path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".woff2",
                                   ".zip", ".pdf", ".ico"}:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for match in token_re.finditer(text):
            # Test fixtures use obvious placeholders; ignore anything with 'xxx'
            if "xxx" in match.group(0).lower():
                continue
            offenders.append((rel, match.group(0)[:12] + "…"))
    assert not offenders, f"possible bot tokens in source: {offenders}"


def test_ci_workflow_exists_and_runs_the_suites():
    wf = ROOT / ".github" / "workflows" / "tests.yml"
    assert wf.exists(), "CI workflow is missing"
    text = wf.read_text(encoding="utf-8")
    assert "pytest tests/backend" in text
    assert "node --test tests/frontend/" in text
    assert "pytest tests/e2e" in text
    # The compatibility path matters most: 3.9 has no tomllib.
    assert "3.9" in text


def test_readme_references_existing_screenshots():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    # Accept both HTML <img src="..."> and Markdown ![](…) image syntax.
    shots = re.findall(r'src="(docs/screenshots/[^"]+)"', readme)
    shots += re.findall(r"!\[[^\]]*\]\((docs/screenshots/[^)]+)\)", readme)
    assert shots, "README has no screenshots"
    for rel in shots:
        assert (ROOT / rel).exists(), f"README points at a missing file: {rel}"


def test_license_is_present():
    assert (ROOT / "LICENSE").exists()
    text = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert "MIT License" in text


def test_repository_stays_small():
    """GitHub warns over 50 MB and rejects single files over 100 MB."""
    total = 0
    oversized = []
    for path, rel in _walk_repo():
        size = path.stat().st_size
        total += size
        if size > 5 * 1024 * 1024:
            oversized.append((rel, size // 1024 // 1024))
    assert not oversized, f"files over 5 MB in the repo: {oversized}"
    assert total < 20 * 1024 * 1024, f"repository is {total / 1024 / 1024:.1f} MB"


def test_prepare_repo_script_is_documented():
    """Users must be pointed at the safe publish path somewhere they look."""
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    docs_index = (ROOT / "docs" / "README.md").read_text(encoding="utf-8")
    combined = readme + docs_index
    assert "github-publish.md" in combined or "prepare_repo.py" in combined, (
        "neither README nor docs/README mentions the safe publish guide"
    )


def test_readme_has_no_headerless_markdown_tables():
    """A table whose first line is the separator renders as raw pipes on GitHub."""
    readme = (ROOT / "README.md").read_text(encoding="utf-8").splitlines()
    for i, line in enumerate(readme):
        if "|" not in line:
            continue  # plain --- horizontal rule, not a table
        if re.fullmatch(r"\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*", line):
            prev = readme[i - 1].strip() if i else ""
            assert prev.startswith("|") and not re.fullmatch(
                r"\s*\|?\s*:?-{3,}:?.*", prev
            ), f"README line {i + 1}: table has no header row -> renders as raw pipes"


def test_readme_images_are_sized():
    """Unsized screenshots get stretched to full column width on GitHub."""
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for tag in re.findall(r"<img[^>]*>", readme):
        if "docs/screenshots/" in tag:
            assert "width=" in tag or "style=" in tag, f"image not sized: {tag[:80]}"


def test_readme_opens_with_an_english_summary():
    """A non-Persian reader must understand the project from the first lines."""
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    head = "\n".join(readme.splitlines()[:14])
    assert "English summary" in head, "README has no English summary at the top"
    ascii_letters = sum(ch.isascii() and ch.isalpha() for ch in head)
    assert ascii_letters > 250, f"English summary too short ({ascii_letters} ascii letters)"


def test_readme_stays_jargon_free_for_foreign_readers():
    """Region-specific workarounds belong in docs/, not on the landing page."""
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for term in ("v2rayN", "10808"):
        assert term not in readme, f"README mentions {term!r}; move it to docs/operations.md"
