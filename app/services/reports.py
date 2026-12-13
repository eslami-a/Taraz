"""Monthly reports computed in SQL, fully user-scoped, reconciled to the list."""

from __future__ import annotations

from typing import Any

from app.db.db import Database
from app.lib import jalali


def _valid_month(month: str) -> tuple[int, int]:
    if not isinstance(month, str) or len(month) != 7 or month[4] != "-":
        raise ValueError("ماه نامعتبر است.")
    if not (month[0:4].isdigit() and month[5:7].isdigit()):
        raise ValueError("ماه نامعتبر است.")
    y, m = int(month[0:4]), int(month[5:7])
    if not (1178 <= y <= 1634 and 1 <= m <= 12):
        raise ValueError("ماه نامعتبر است.")
    return y, m


def month_report(
    db: Database, user_id: int, month: str, include_demo: bool = True
) -> dict[str, Any]:
    """Totals + category breakdown + previous-month comparison for one month."""
    y, m = _valid_month(month)
    py, pm = jalali.prev_month(y, m)
    prev_month = f"{py:04d}-{pm:02d}"
    demo_clause = "" if include_demo else " AND is_demo = 0"

    with db.connect() as conn:
        totals = conn.execute(
            "SELECT"
            " COALESCE(SUM(CASE WHEN type = 'income' THEN amount_rials END), 0) AS income,"
            " COALESCE(SUM(CASE WHEN type = 'expense' THEN amount_rials END), 0) AS expense,"
            " COUNT(*) AS tx_count,"
            " COALESCE(SUM(is_demo), 0) AS demo_count "
            "FROM transactions WHERE user_id = ? AND substr(tx_date, 1, 7) = ?"
            f"{demo_clause}",
            (user_id, month),
        ).fetchone()

        by_category = conn.execute(
            "SELECT c.id AS category_id, c.name, c.color, c.icon, t.type AS type,"
            " SUM(t.amount_rials) AS total_rials, COUNT(*) AS count "
            "FROM transactions t JOIN categories c ON c.id = t.category_id AND c.user_id = t.user_id "
            "WHERE t.user_id = ? AND substr(t.tx_date, 1, 7) = ?"
            f"{demo_clause.replace('is_demo', 't.is_demo')} "
            "GROUP BY c.id, c.name, c.color, c.icon, t.type "
            "ORDER BY total_rials DESC",
            (user_id, month),
        ).fetchall()

        prev = conn.execute(
            "SELECT"
            " COALESCE(SUM(CASE WHEN type = 'income' THEN amount_rials END), 0) AS income,"
            " COALESCE(SUM(CASE WHEN type = 'expense' THEN amount_rials END), 0) AS expense,"
            " COUNT(*) AS tx_count "
            "FROM transactions WHERE user_id = ? AND substr(tx_date, 1, 7) = ?"
            f"{demo_clause}",
            (user_id, prev_month),
        ).fetchone()

        total_demo_available = conn.execute(
            "SELECT COUNT(*) FROM transactions WHERE user_id = ? AND is_demo = 1", (user_id,)
        ).fetchone()[0]

        daily = conn.execute(
            "SELECT substr(tx_date, 9, 2) AS day, type, SUM(amount_rials) AS total "
            "FROM transactions WHERE user_id = ? AND substr(tx_date, 1, 7) = ?"
            f"{demo_clause} GROUP BY substr(tx_date, 9, 2), type",
            (user_id, month),
        ).fetchall()

    income = int(totals["income"])
    expense = int(totals["expense"])
    categories = [
        {
            "id": r["category_id"],
            "name": r["name"],
            "color": r["color"],
            "icon": r["icon"],
            "type": r["type"],
            "total_rials": int(r["total_rials"]),
            "count": int(r["count"]),
        }
        for r in by_category
    ]
    # Reconcile: the breakdown must sum exactly to the totals.
    expense_from_cats = sum(c["total_rials"] for c in categories if c["type"] == "expense")
    income_from_cats = sum(c["total_rials"] for c in categories if c["type"] == "income")
    if expense_from_cats != expense or income_from_cats != income:
        raise RuntimeError("گزارش با تراکنش‌ها هم‌خوان نیست.")  # programming error guard

    day_map: list[dict[str, Any]] = []
    days_in_month = jalali.jalali_month_length(y, m)
    exp_by_day = {int(r["day"]): int(r["total"]) for r in daily if r["type"] == "expense"}
    inc_by_day = {int(r["day"]): int(r["total"]) for r in daily if r["type"] == "income"}
    for d in range(1, days_in_month + 1):
        day_map.append(
            {"day": d, "expense": exp_by_day.get(d, 0), "income": inc_by_day.get(d, 0)}
        )

    return {
        "month": month,
        "year": y,
        "month_number": m,
        "income_rials": income,
        "expense_rials": expense,
        "net_rials": income - expense,
        "tx_count": int(totals["tx_count"]),
        "demo_count": int(totals["demo_count"]),
        "demo_available": int(total_demo_available),
        "include_demo": include_demo,
        "categories": categories,
        "daily": day_map,
        "previous": {
            "month": prev_month,
            "income_rials": int(prev["income"]),
            "expense_rials": int(prev["expense"]),
            "tx_count": int(prev["tx_count"]),
        },
    }


def dashboard_summary(
    db: Database, user_id: int, month: str, include_demo: bool = True
) -> dict[str, Any]:
    y, m = _valid_month(month)
    demo_clause = "" if include_demo else " AND is_demo = 0"
    with db.connect() as conn:
        totals = conn.execute(
            "SELECT"
            " COALESCE(SUM(CASE WHEN type = 'income' THEN amount_rials END), 0) AS income,"
            " COALESCE(SUM(CASE WHEN type = 'expense' THEN amount_rials END), 0) AS expense,"
            " COUNT(*) AS tx_count,"
            " COALESCE(SUM(is_demo), 0) AS demo_count "
            "FROM transactions WHERE user_id = ? AND substr(tx_date, 1, 7) = ?"
            f"{demo_clause}",
            (user_id, month),
        ).fetchone()
    income = int(totals["income"])
    expense = int(totals["expense"])
    return {
        "month": month,
        "income_rials": income,
        "expense_rials": expense,
        "net_rials": income - expense,
        "tx_count": int(totals["tx_count"]),
        "demo_count": int(totals["demo_count"]),
    }
