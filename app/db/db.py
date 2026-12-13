"""SQLite access layer: connections, migrations, transactions, consistent backups.

Design notes
------------
* WAL journal mode with ``synchronous=NORMAL`` and a busy timeout so the bot
  thread and HTTP handlers can read/write concurrently without corruption.
* One short-lived connection per operation (checkout from a thread-local is
  unnecessary for this scale); WAL readers never block writers.
* Every money write is a Python ``int`` validated before it reaches SQLite.
* Row-level authorization: every statement that touches user data filters by
  the internal ``user_id`` derived from the validated Telegram identity —
  callers never pass a client-supplied user id.
* ``VACUUM INTO`` produces a consistent snapshot (safe with WAL) for backups.
"""

from __future__ import annotations

import logging
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

log = logging.getLogger("taraz.db")

SCHEMA_VERSION = 1
_MIGRATION_LOCK = threading.Lock()


def _connect(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path), timeout=15, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = NORMAL")
    conn.execute("PRAGMA busy_timeout = 15000")
    conn.execute("PRAGMA temp_store = MEMORY")
    return conn


class Database:
    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self._setup_done = False

    # ----------------------------------------------------------------- setup
    def ensure_ready(self, migrations_dir: Path) -> None:
        """Create parent dirs, apply pending migrations, verify integrity."""
        with _MIGRATION_LOCK:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            (self.path.parent / "backups").mkdir(parents=True, exist_ok=True)
            self._migrate(migrations_dir)
            self._setup_done = True

    def _migrate(self, migrations_dir: Path) -> None:
        with self.connect() as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS schema_migrations ("
                " version INTEGER PRIMARY KEY,"
                " filename TEXT NOT NULL,"
                " applied_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')))"
            )
            applied = {
                row["version"]
                for row in conn.execute("SELECT version FROM schema_migrations")
            }
            files = sorted(migrations_dir.glob("*.sql"))
            for file in files:
                try:
                    version = int(file.name.split("_", 1)[0])
                except (ValueError, IndexError):
                    log.warning("Ignoring migration without numeric prefix: %s", file.name)
                    continue
                if version in applied:
                    continue
                script = file.read_text(encoding="utf-8")
                log.info("Applying migration %s", file.name)
                # executescript manages its own transaction boundary. All DDL uses
                # IF NOT EXISTS, so a crash between the script and the bookkeeping
                # insert is safe to retry on next start.
                conn.executescript(script)
                conn.execute(
                    "INSERT INTO schema_migrations(version, filename) VALUES (?, ?)",
                    (version, file.name),
                )
            check = conn.execute("PRAGMA integrity_check").fetchone()[0]
            if check != "ok":
                raise sqlite3.DatabaseError(f"SQLite integrity check failed: {check}")

    # -------------------------------------------------------------- lifecycle
    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = _connect(self.path)
        try:
            yield conn
        finally:
            conn.close()

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        """Explicit write transaction (IMMEDIATE acquires the write lock early)."""
        conn = _connect(self.path)
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.execute("COMMIT")
        except Exception:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        finally:
            conn.close()

    def query(self, sql: str, params: tuple | dict = ()) -> list[sqlite3.Row]:
        with self.connect() as conn:
            return list(conn.execute(sql, params))

    def query_one(self, sql: str, params: tuple | dict = ()) -> sqlite3.Row | None:
        with self.connect() as conn:
            return conn.execute(sql, params).fetchone()

    def execute(self, sql: str, params: tuple | dict = ()) -> int:
        with self.tx() as conn:
            cur = conn.execute(sql, params)
            return cur.rowcount

    # --------------------------------------------------------------- backups
    def backup_to(self, destination: Path) -> Path:
        """Consistent snapshot using ``VACUUM INTO`` (safe with WAL)."""
        destination.parent.mkdir(parents=True, exist_ok=True)
        tmp = destination.with_suffix(destination.suffix + ".tmp")
        if tmp.exists():
            tmp.unlink()
        with self.connect() as conn:
            conn.execute("VACUUM INTO ?", (str(tmp),))
        tmp.replace(destination)
        log.info("Database backup written to %s", destination.name)
        return destination

    def integrity_ok(self) -> bool:
        try:
            row = self.query_one("PRAGMA integrity_check")
            return bool(row and row[0] == "ok")
        except sqlite3.Error:
            return False

    def stats(self) -> dict[str, Any]:
        row = self.query_one(
            "SELECT (SELECT COUNT(*) FROM users) AS users,"
            " (SELECT COUNT(*) FROM transactions) AS transactions"
        )
        return dict(row) if row else {}
