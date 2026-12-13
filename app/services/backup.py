"""Consistent local database snapshots (owner-only, never served over the API).

The Mini App UI never offers a multi-user database download. Backups exist for
the person running the PC: they are written by ``VACUUM INTO`` (a consistent
snapshot even in WAL mode) into ``database/backups/`` and pruned to the most
recent N files. A snapshot contains ALL local users' data, so it must be
treated as private and never shared.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from pathlib import Path

from app.db.db import Database

log = logging.getLogger("taraz.backup")

_NAME_RE = re.compile(r"^taraz-backup-\d{8}-\d{6}\.db$")
KEEP = 10


def create_backup(db: Database, backup_dir: Path) -> Path:
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    target = backup_dir / f"taraz-backup-{stamp}.db"
    db.backup_to(target)
    _prune(backup_dir)
    return target


def list_backups(backup_dir: Path) -> list[dict]:
    if not backup_dir.exists():
        return []
    out = []
    for p in sorted(backup_dir.iterdir(), reverse=True):
        if p.is_file() and _NAME_RE.match(p.name):
            stat = p.stat()
            out.append({
                "name": p.name,
                "size": stat.st_size,
                "modified": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc)
                .strftime("%Y-%m-%d %H:%M UTC"),
            })
    return out


def _prune(backup_dir: Path) -> None:
    files = [p for p in sorted(backup_dir.iterdir()) if _NAME_RE.match(p.name)]
    for old in files[:-KEEP]:
        try:
            old.unlink()
        except OSError:
            log.warning("Could not prune old backup %s", old.name)


def restore_instructions(db_path: Path) -> str:
    return (
        "Restore: close the app (START.bat window), copy the backup file over "
        f"database/{db_path.name} (remove the -wal and -shm files first), "
        "then run START.bat again."
    )
