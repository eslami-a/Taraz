"""ساخت بستهٔ نهایی پروژه (ZIP) — بدون راز، بدون داده، بدون کش.

استفاده:
    python scripts/package.py            # می‌سازد: Taraz-<تاریخ>.zip در ریشهٔ پروژه

این اسکریپت همان معیارهای تحویل است:
* شامل: کد app/ و frontend/، اسکریپت‌ها، تست‌ها، docs/، database/migrations و
  database/README.md، START.bat، requirements.txt، README.md، config/taraz.example.toml
* خارج: پایگاه‌داده (taraz.db)، پشتیبان‌ها (backups)، کلید نشست (session.key)،
  رازها (config/secret.toml)، پوشه‌های .venv / venv / __pycache__ / node_modules /
  .pytest_cache، لاگ‌ها، کلید تونل (tools/)، فایل‌های موقت و خودِ ZIPها.

نکته: خروجی عمداً در «ریشهٔ پروژه» ساخته می‌شود، نه در پوشه‌ای به اسم dist؛
چون برخی محیط‌ها (از جمله فضای کاری Arena) پوشه‌های dist/ را به‌عنوان
«خروجی ساخت» نادیده می‌گیرند و فایل عملاً گم می‌شود.
"""

from __future__ import annotations

import datetime as _dt
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# نام پوشه‌ها/پسوندهایی که هرگز داخل ZIP نمی‌روند
EXCLUDED_DIRS = {
    "__pycache__", ".venv", "venv", ".pytest_cache", ".mypy_cache", ".ruff_cache",
    "node_modules", "dist", "build", "tools", ".git", "logs", ".arena",
    # Development/portfolio material: the shipped app does not need the
    # presentation PDF or its source assets.
    "portfolio", ".github",
}
EXCLUDED_FILES = {
    "taraz.db", "taraz.db-wal", "taraz.db-shm", "session.key", "secret.toml",
    "taraz.toml",
    # Design source for the icon set; the shipped sizes are all derived already.
    "master-512.png",
}
DATABASE_ALLOW = {"README.md", "migrations"}


def _allowed(rel: Path) -> bool:
    parts = rel.parts
    if any(p in EXCLUDED_DIRS for p in parts):
        return False
    if rel.name in EXCLUDED_FILES or rel.suffix in {".pyc", ".pyo"}:
        return False
    if rel.suffix == ".zip":
        return False
    if parts and parts[0] == "database":
        if len(parts) >= 2 and parts[1] not in DATABASE_ALLOW:
            return False
        if rel.suffix == ".db":
            return False
    if parts and parts[0] == "runtime":
        return False
    return True


def main() -> int:
    if not (ROOT / "app" / "main.py").exists():
        print("Run this script from the project root.")
        return 1
    stamp = _dt.datetime.now().strftime("%Y%m%d")
    out = ROOT / f"Taraz-{stamp}.zip"
    count = 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(ROOT.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(ROOT)
            if not _allowed(rel):
                continue
            zf.write(path, Path("Taraz") / rel)
            count += 1
    size_mb = out.stat().st_size / (1024 * 1024)
    print(f"OK  {out}  ({count} files, {size_mb:.1f} MB)")
    # Stale copies are a support trap: keep exactly one fresh archive.
    for old in ROOT.glob("Taraz-*.zip"):
        if old != out:
            old.unlink()
            print(f"removed stale archive: {old.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
