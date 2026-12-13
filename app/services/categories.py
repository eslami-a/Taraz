"""Per-user categories. Every statement is scoped by the authenticated user_id."""

from __future__ import annotations

import re
import sqlite3
from typing import Any

from app.db.db import Database
from app.services.catalog import ALLOWED_ICONS, ALLOWED_COLORS, MAX_CATEGORIES_PER_USER
from app.lib.text import clean_name

_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


class CategoryError(ValueError):
    pass


def list_categories(db: Database, user_id: int, include_archived: bool = True) -> list[dict[str, Any]]:
    rows = db.query(
        "SELECT c.*, (SELECT COUNT(*) FROM transactions t"
        " WHERE t.category_id = c.id AND t.user_id = c.user_id) AS usage_count"
        " FROM categories c WHERE c.user_id = ?"
        " ORDER BY c.type, c.sort_order, c.id",
        (user_id,),
    )
    result = [dict(r) for r in rows]
    if not include_archived:
        result = [r for r in result if not r["archived"]]
    return result


def get_category(db: Database, user_id: int, category_id: int) -> dict[str, Any] | None:
    """Fetch a category **belonging to** the user. Cross-user ids return None."""
    if not isinstance(category_id, int) or isinstance(category_id, bool):
        return None
    row = db.query_one(
        "SELECT * FROM categories WHERE id = ? AND user_id = ?", (category_id, user_id)
    )
    return dict(row) if row else None


def _validate_type(ctype: str) -> str:
    if ctype not in ("expense", "income"):
        raise CategoryError("نوع دسته نامعتبر است.")
    return ctype


def _validate_color(color: str | None) -> str:
    if not color:
        return ALLOWED_COLORS[0]
    if not _COLOR_RE.match(color):
        raise CategoryError("رنگ نامعتبر است.")
    return color.lower()


def _validate_icon(icon: str | None) -> str:
    if not icon:
        return "tag"
    if icon not in ALLOWED_ICONS:
        raise CategoryError("آیکون نامعتبر است.")
    return icon


def create_category(
    db: Database,
    user_id: int,
    name: str,
    ctype: str,
    color: str | None = None,
    icon: str | None = None,
) -> dict[str, Any]:
    _validate_type(ctype)
    clean = clean_name(name)
    color_v = _validate_color(color)
    icon_v = _validate_icon(icon)
    with db.tx() as conn:
        count = conn.execute(
            "SELECT COUNT(*) FROM categories WHERE user_id = ?", (user_id,)
        ).fetchone()[0]
        if count >= MAX_CATEGORIES_PER_USER:
            raise CategoryError("تعداد دسته‌ها به سقف مجاز رسیده است.")
        exists = conn.execute(
            "SELECT 1 FROM categories WHERE user_id = ? AND type = ? AND name = ?",
            (user_id, ctype, clean),
        ).fetchone()
        if exists:
            raise CategoryError("دسته‌ای با این نام در همین نوع وجود دارد.")
        cur = conn.execute(
            "INSERT INTO categories(user_id, name, type, color, icon, is_default, sort_order)"
            " VALUES (?, ?, ?, ?, ?, 0, 200)",
            (user_id, clean, ctype, color_v, icon_v),
        )
        cid = int(cur.lastrowid)
        row = conn.execute("SELECT * FROM categories WHERE id = ?", (cid,)).fetchone()
    return dict(row)


def update_category(
    db: Database,
    user_id: int,
    category_id: int,
    name: str | None = None,
    color: str | None = None,
    icon: str | None = None,
    archived: bool | None = None,
) -> dict[str, Any]:
    cat = get_category(db, user_id, category_id)
    if cat is None:
        raise CategoryError("دسته پیدا نشد.")
    sets: list[str] = []
    params: list[Any] = []
    if name is not None:
        clean = clean_name(name)
        if clean != cat["name"]:
            dup = db.query_one(
                "SELECT 1 FROM categories WHERE user_id = ? AND type = ? AND name = ? AND id != ?",
                (user_id, cat["type"], clean, category_id),
            )
            if dup:
                raise CategoryError("دسته‌ای با این نام در همین نوع وجود دارد.")
            sets.append("name = ?")
            params.append(clean)
    if color is not None:
        sets.append("color = ?")
        params.append(_validate_color(color))
    if icon is not None:
        sets.append("icon = ?")
        params.append(_validate_icon(icon))
    if archived is not None:
        sets.append("archived = ?")
        params.append(1 if archived else 0)
    if not sets:
        return cat
    sets.append("updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now')")
    with db.tx() as conn:
        cur = conn.execute(
            f"UPDATE categories SET {', '.join(sets)} WHERE id = ? AND user_id = ?",
            (*params, category_id, user_id),
        )
        if cur.rowcount == 0:
            raise CategoryError("دسته پیدا نشد.")
        row = conn.execute("SELECT * FROM categories WHERE id = ?", (category_id,)).fetchone()
    return dict(row)


def delete_category(db: Database, user_id: int, category_id: int) -> bool:
    """Hard-delete only unused categories. Used categories must be archived instead."""
    cat = get_category(db, user_id, category_id)
    if cat is None:
        raise CategoryError("دسته پیدا نشد.")
    with db.tx() as conn:
        used = conn.execute(
            "SELECT COUNT(*) FROM transactions WHERE category_id = ? AND user_id = ?",
            (category_id, user_id),
        ).fetchone()[0]
        if used:
            raise CategoryError("این دسته در تراکنش‌ها استفاده شده؛ به‌جای حذف، آن را بایگانی کنید.")
        conn.execute("DELETE FROM categories WHERE id = ? AND user_id = ?", (category_id, user_id))
        conn.execute(
            "UPDATE users SET last_expense_category_id = NULL WHERE id = ? AND last_expense_category_id = ?",
            (user_id, category_id),
        )
        conn.execute(
            "UPDATE users SET last_income_category_id = NULL WHERE id = ? AND last_income_category_id = ?",
            (user_id, category_id),
        )
    return True


def pick_default_category(
    db: Database, user: dict[str, Any], ctype: str
) -> dict[str, Any] | None:
    """Last-used category of that type, else a sensible active default."""
    column = "last_income_category_id" if ctype == "income" else "last_expense_category_id"
    last_id = user.get(column)
    if last_id:
        row = db.query_one(
            "SELECT * FROM categories WHERE id = ? AND user_id = ? AND type = ? AND archived = 0",
            (last_id, user["id"], ctype),
        )
        if row:
            return dict(row)
    row = db.query_one(
        "SELECT * FROM categories WHERE user_id = ? AND type = ? AND archived = 0"
        " ORDER BY is_default DESC, sort_order, id LIMIT 1",
        (user["id"], ctype),
    )
    return dict(row) if row else None
