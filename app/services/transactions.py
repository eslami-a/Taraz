"""Transaction repository — every query is scoped by the authenticated user.

Money is integer rials; dates are validated Jalali ``YYYY-MM-DD`` strings.
"""

from __future__ import annotations

import sqlite3
import time
from typing import Any

from app.db.db import Database
from app.lib import jalali
from app.lib.money import MAX_AMOUNT_RIALS
from app.lib.text import clean_note

PAGE_SIZE_DEFAULT = 25
PAGE_SIZE_MAX = 100
_IDEMP_RE = __import__("re").compile(r"^[A-Za-z0-9_-]{1,64}$")


class TransactionError(ValueError):
    pass


class NotFound(Exception):
    pass


def _validate_type(t: str) -> str:
    if t not in ("expense", "income"):
        raise TransactionError("نوع تراکنش نامعتبر است.")
    return t


def _validate_amount(amount_rials: Any) -> int:
    if not isinstance(amount_rials, int) or isinstance(amount_rials, bool):
        raise TransactionError("مبلغ باید عدد صحیح باشد.")
    if amount_rials <= 0:
        raise TransactionError("مبلغ باید بزرگ‌تر از صفر باشد.")
    if amount_rials > MAX_AMOUNT_RIALS:
        raise TransactionError("مبلغ واردشده بیش از حد بزرگ است.")
    return amount_rials


def _validate_date(tx_date: str) -> tuple[int, int, int]:
    parsed = jalali.parse_ymd(tx_date)
    if parsed is None:
        raise TransactionError("تاریخ نامعتبر است.")
    return parsed


def _validate_idempotency(key: str | None) -> str | None:
    if key is None:
        return None
    if not isinstance(key, str) or not _IDEMP_RE.match(key):
        raise TransactionError("کلید یکتاسازی نامعتبر است.")
    return key


def create_transaction(
    db: Database,
    user_id: int,
    category_id: int,
    txn_type: str,
    amount_rials: int,
    tx_date: str,
    note: str | None = None,
    idempotency_key: str | None = None,
) -> tuple[dict[str, Any], bool]:
    """Insert a transaction. Returns ``(row, created)``.

    If ``idempotency_key`` was already used by this user, the existing row is
    returned with ``created=False`` — retries never duplicate a save.
    """
    _validate_type(txn_type)
    amount = _validate_amount(amount_rials)
    _validate_date(tx_date)
    note_clean = clean_note(note)
    idem = _validate_idempotency(idempotency_key)
    if not isinstance(category_id, int) or isinstance(category_id, bool):
        raise TransactionError("دسته نامعتبر است.")

    with db.tx() as conn:
        if idem:
            existing = conn.execute(
                "SELECT * FROM transactions WHERE user_id = ? AND idempotency_key = ?",
                (user_id, idem),
            ).fetchone()
            if existing:
                return _hydrate(conn, existing), False

        cat = conn.execute(
            "SELECT * FROM categories WHERE id = ? AND user_id = ?", (category_id, user_id)
        ).fetchone()
        if cat is None:
            raise TransactionError("دسته نامعتبر است.")
        if cat["archived"]:
            raise TransactionError("این دسته بایگانی شده است.")
        if cat["type"] != txn_type:
            raise TransactionError("نوع تراکنش با نوع دسته هم‌خوانی ندارد.")

        cur = conn.execute(
            "INSERT INTO transactions(user_id, category_id, type, amount_rials, tx_date,"
            " note, is_demo, idempotency_key) VALUES (?, ?, ?, ?, ?, ?, 0, ?)",
            (user_id, category_id, txn_type, amount, tx_date, note_clean, idem),
        )
        txn_id = int(cur.lastrowid)
        column = "last_income_category_id" if txn_type == "income" else "last_expense_category_id"
        conn.execute(f"UPDATE users SET {column} = ? WHERE id = ?", (category_id, user_id))
        row = conn.execute("SELECT * FROM transactions WHERE id = ?", (txn_id,)).fetchone()
        return _hydrate(conn, row), True


def _hydrate(conn: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    cat = conn.execute(
        "SELECT id, name, color, icon, type FROM categories WHERE id = ?", (row["category_id"],)
    ).fetchone()
    data["category"] = dict(cat) if cat else None
    return data


def get_transaction(db: Database, user_id: int, txn_id: int) -> dict[str, Any] | None:
    if not isinstance(txn_id, int) or isinstance(txn_id, bool):
        return None
    with db.connect() as conn:
        row = conn.execute(
            "SELECT * FROM transactions WHERE id = ? AND user_id = ?", (txn_id, user_id)
        ).fetchone()
        return _hydrate(conn, row) if row else None


def list_transactions(
    db: Database,
    user_id: int,
    month: str | None = None,  # "YYYY-MM" Jalali
    date_from: str | None = None,
    date_to: str | None = None,
    txn_type: str | None = None,
    category_id: int | None = None,
    search: str | None = None,
    include_demo: bool = True,
    limit: int = PAGE_SIZE_DEFAULT,
    offset: int = 0,
) -> dict[str, Any]:
    limit = max(1, min(int(limit), PAGE_SIZE_MAX))
    offset = max(0, int(offset))
    where = ["t.user_id = ?"]
    params: list[Any] = [user_id]

    if month is not None:
        if not _valid_month(month):
            raise TransactionError("ماه نامعتبر است.")
        where.append("substr(t.tx_date, 1, 7) = ?")
        params.append(month)
    if date_from is not None:
        _validate_date(date_from)
        where.append("t.tx_date >= ?")
        params.append(date_from)
    if date_to is not None:
        _validate_date(date_to)
        where.append("t.tx_date <= ?")
        params.append(date_to)
    if txn_type is not None:
        where.append("t.type = ?")
        params.append(_validate_type(txn_type))
    if category_id is not None:
        where.append("t.category_id = ?")
        params.append(int(category_id))
    if search:
        term = search.strip()[:100]
        if term:
            escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            where.append("(t.note LIKE ? ESCAPE '\\' OR c.name LIKE ? ESCAPE '\\')")
            params.extend([f"%{escaped}%", f"%{escaped}%"])
    if not include_demo:
        where.append("t.is_demo = 0")

    clause = " AND ".join(where)
    base = (
        "FROM transactions t JOIN categories c ON c.id = t.category_id"
        " AND c.user_id = t.user_id "
        f"WHERE {clause}"
    )
    with db.connect() as conn:
        total = conn.execute(f"SELECT COUNT(*) {base}", params).fetchone()[0]
        summary = conn.execute(
            "SELECT"
            " COALESCE(SUM(CASE WHEN t.type = 'income' THEN t.amount_rials END), 0) AS income,"
            " COALESCE(SUM(CASE WHEN t.type = 'expense' THEN t.amount_rials END), 0) AS expense,"
            " COALESCE(SUM(CASE WHEN t.is_demo = 1 THEN 1 ELSE 0 END), 0) AS demo_count "
            f"{base}",
            params,
        ).fetchone()
        rows = conn.execute(
            "SELECT t.*, c.name AS category_name, c.color AS category_color,"
            " c.icon AS category_icon "
            f"{base} ORDER BY t.tx_date DESC, t.id DESC LIMIT ? OFFSET ?",
            (*params, limit, offset),
        ).fetchall()

    items = []
    for r in rows:
        d = dict(r)
        d["category"] = {
            "id": d.pop("category_id"),
            "name": d.pop("category_name"),
            "color": d.pop("category_color"),
            "icon": d.pop("category_icon"),
            "type": d["type"],
        }
        items.append(d)
    return {
        "items": items,
        "total": total,
        "limit": limit,
        "offset": offset,
        "summary": {
            "income_rials": summary["income"],
            "expense_rials": summary["expense"],
            "demo_count": summary["demo_count"],
        },
    }


def _valid_month(month: str) -> bool:
    if not isinstance(month, str) or len(month) != 7 or month[4] != "-":
        return False
    if not (month[0:4].isdigit() and month[5:7].isdigit()):
        return False
    y, m = int(month[0:4]), int(month[5:7])
    return 1178 <= y <= 1634 and 1 <= m <= 12


def update_transaction(
    db: Database,
    user_id: int,
    txn_id: int,
    category_id: int | None = None,
    txn_type: str | None = None,
    amount_rials: int | None = None,
    tx_date: str | None = None,
    note: str | None = None,
    note_provided: bool = False,
) -> dict[str, Any]:
    with db.tx() as conn:
        row = conn.execute(
            "SELECT * FROM transactions WHERE id = ? AND user_id = ?", (txn_id, user_id)
        ).fetchone()
        if row is None:
            raise NotFound
        new_type = _validate_type(txn_type) if txn_type is not None else row["type"]
        new_cat_id = row["category_id"] if category_id is None else category_id
        if not isinstance(new_cat_id, int) or isinstance(new_cat_id, bool):
            raise TransactionError("دسته نامعتبر است.")
        cat = conn.execute(
            "SELECT * FROM categories WHERE id = ? AND user_id = ?", (new_cat_id, user_id)
        ).fetchone()
        if cat is None:
            raise TransactionError("دسته نامعتبر است.")
        if cat["type"] != new_type:
            raise TransactionError("نوع تراکنش با نوع دسته هم‌خوانی ندارد.")
        sets = ["category_id = ?", "type = ?"]
        params: list[Any] = [new_cat_id, new_type]
        if amount_rials is not None:
            sets.append("amount_rials = ?")
            params.append(_validate_amount(amount_rials))
        if tx_date is not None:
            _validate_date(tx_date)
            sets.append("tx_date = ?")
            params.append(tx_date)
        if note_provided:
            sets.append("note = ?")
            params.append(clean_note(note))
        sets.append("updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now')")
        conn.execute(
            f"UPDATE transactions SET {', '.join(sets)} WHERE id = ? AND user_id = ?",
            (*params, txn_id, user_id),
        )
        updated = conn.execute(
            "SELECT * FROM transactions WHERE id = ? AND user_id = ?", (txn_id, user_id)
        ).fetchone()
        return _hydrate(conn, updated)


def delete_transaction(db: Database, user_id: int, txn_id: int) -> bool:
    with db.tx() as conn:
        cur = conn.execute(
            "DELETE FROM transactions WHERE id = ? AND user_id = ?", (txn_id, user_id)
        )
        if cur.rowcount == 0:
            raise NotFound
    return True


def recent_transactions(db: Database, user_id: int, limit: int = 6, include_demo: bool = True) -> list[dict[str, Any]]:
    demo_clause = "" if include_demo else " AND is_demo = 0"
    rows = db.query(
        "SELECT t.*, c.name AS category_name, c.color AS category_color,"
        " c.icon AS category_icon FROM transactions t"
        " JOIN categories c ON c.id = t.category_id AND c.user_id = t.user_id"
        f" WHERE t.user_id = ?{demo_clause} ORDER BY t.tx_date DESC, t.id DESC LIMIT ?",
        (user_id, max(1, min(limit, 50))),
    )
    out = []
    for r in rows:
        d = dict(r)
        d["category"] = {
            "id": d.pop("category_id"),
            "name": d.pop("category_name"),
            "color": d.pop("category_color"),
            "icon": d.pop("category_icon"),
            "type": d["type"],
        }
        out.append(d)
    return out


def now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
