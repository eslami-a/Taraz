"""User repository + per-user settings. Identity is always derived server-side."""

from __future__ import annotations

import logging
import sqlite3
from typing import Any

from app.db.db import Database
from app.lib import tzutil
from app.services.catalog import DEFAULT_CATEGORIES

log = logging.getLogger("taraz.users")

VALID_THEMES = {"system", "light", "dark"}
VALID_CURRENCIES = {"toman", "rial"}


class UserNotFound(Exception):
    pass


class SettingsError(ValueError):
    pass


def upsert_user(
    db: Database,
    telegram_user_id: int,
    username: str | None,
    first_name: str | None,
    last_name: str | None,
    language_code: str | None,
) -> dict[str, Any]:
    """Create the user (with default categories) or refresh profile fields.

    Called **only** after the Telegram ``initData`` signature has been verified.
    """
    if not isinstance(telegram_user_id, int) or telegram_user_id <= 0:
        raise ValueError("invalid telegram user id")

    with db.tx() as conn:
        row = conn.execute(
            "SELECT id FROM users WHERE telegram_user_id = ?", (telegram_user_id,)
        ).fetchone()
        if row is None:
            cur = conn.execute(
                "INSERT INTO users(telegram_user_id, username, first_name, last_name, language_code)"
                " VALUES (?, ?, ?, ?, ?)",
                (telegram_user_id, _clip(username, 64), _clip(first_name, 64),
                 _clip(last_name, 64), _clip(language_code, 16)),
            )
            user_id = int(cur.lastrowid)
            _seed_default_categories(conn, user_id)
            log.info("Created user %s (internal id %s) with default categories",
                     "tg#" + str(telegram_user_id)[:4] + "…", user_id)
        else:
            user_id = int(row["id"])
            conn.execute(
                "UPDATE users SET username = ?, first_name = ?, last_name = ?,"
                " language_code = ?, updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now')"
                " WHERE id = ?",
                (_clip(username, 64), _clip(first_name, 64), _clip(last_name, 64),
                 _clip(language_code, 16), user_id),
            )
        user = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return dict(user)


def _clip(value: str | None, limit: int) -> str | None:
    if value is None:
        return None
    s = str(value).replace("\x00", "").strip()
    return s[:limit] if s else None


def _seed_default_categories(conn: sqlite3.Connection, user_id: int) -> None:
    for key, name, ctype, color, icon, order in DEFAULT_CATEGORIES:
        conn.execute(
            "INSERT INTO categories(user_id, name, type, color, icon, is_default, sort_order)"
            " VALUES (?, ?, ?, ?, ?, 1, ?)",
            (user_id, name, ctype, color, icon, order),
        )


def get_user_by_internal_id(db: Database, user_id: int) -> dict[str, Any] | None:
    row = db.query_one("SELECT * FROM users WHERE id = ?", (user_id,))
    return dict(row) if row else None


def get_user_by_telegram_id(db: Database, telegram_user_id: int) -> dict[str, Any] | None:
    row = db.query_one("SELECT * FROM users WHERE telegram_user_id = ?", (telegram_user_id,))
    return dict(row) if row else None


def update_settings(
    db: Database,
    user_id: int,
    theme: str | None = None,
    display_currency: str | None = None,
    timezone_name: str | None = None,
) -> dict[str, Any]:
    """Update user settings with validation. Returns the fresh user row."""
    sets: list[str] = []
    params: list[Any] = []
    if theme is not None:
        if theme not in VALID_THEMES:
            raise SettingsError("حالت نمایش نامعتبر است.")
        sets.append("theme = ?")
        params.append(theme)
    if display_currency is not None:
        if display_currency not in VALID_CURRENCIES:
            raise SettingsError("واحد پول نامعتبر است.")
        sets.append("display_currency = ?")
        params.append(display_currency)
    if timezone_name is not None:
        if not tzutil.is_known_zone(timezone_name):
            raise SettingsError("منطقه زمانی نامعتبر است.")
        sets.append("timezone = ?")
        params.append(timezone_name)
    if not sets:
        user = get_user_by_internal_id(db, user_id)
        if not user:
            raise UserNotFound
        return user
    sets.append("updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now')")
    with db.tx() as conn:
        cur = conn.execute(
            f"UPDATE users SET {', '.join(sets)} WHERE id = ?", (*params, user_id)
        )
        if cur.rowcount == 0:
            raise UserNotFound
        user = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return dict(user)


def set_last_category(db: Database, user_id: int, category_id: int, txn_type: str) -> None:
    column = "last_income_category_id" if txn_type == "income" else "last_expense_category_id"
    with db.tx() as conn:
        conn.execute(f"UPDATE users SET {column} = ? WHERE id = ?", (category_id, user_id))


def set_theme_only(db: Database, user_id: int, theme: str) -> None:
    if theme not in VALID_THEMES:
        return
    with db.tx() as conn:
        conn.execute("UPDATE users SET theme = ? WHERE id = ?", (theme, user_id))
