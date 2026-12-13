"""CSV export of the authenticated user's own transactions (no other users)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.db.db import Database
from app.lib import jalali
from app.lib.csvsafe import build_csv
from app.lib.money import amount_for_display, currency_label

_HEADER = [
    "تاریخ (شمسی)",
    "روز هفته",
    "نوع",
    "دسته",
    "مبلغ",
    "واحد",
    "یادداشت",
    "داده آزمایشی",
]


def export_transactions_csv(
    db: Database, user: dict[str, Any], include_demo: bool = True
) -> tuple[str, bytes, int]:
    """Return ``(filename, csv_bytes, row_count)`` for the current user only."""
    user_id = int(user["id"])
    currency = user["display_currency"]
    where = "t.user_id = ?" + ("" if include_demo else " AND t.is_demo = 0")
    rows = db.query(
        "SELECT t.tx_date, t.type, t.amount_rials, t.note, t.is_demo, c.name AS category_name"
        " FROM transactions t JOIN categories c ON c.id = t.category_id AND c.user_id = t.user_id"
        f" WHERE {where} ORDER BY t.tx_date, t.id",
        (user_id,),
    )
    out: list[list[str]] = [list(_HEADER)]
    for r in rows:
        y, m, d = int(r["tx_date"][:4]), int(r["tx_date"][5:7]), int(r["tx_date"][8:10])
        wd = jalali.weekday_index(y, m, d)
        out.append([
            r["tx_date"],
            jalali.WEEKDAY_NAMES[wd],
            "درآمد" if r["type"] == "income" else "هزینه",
            r["category_name"],
            amount_for_display(int(r["amount_rials"]), currency),
            currency_label(currency),
            r["note"] or "",
            "بله" if r["is_demo"] else "خیر",
        ])
    payload = build_csv(out)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    return f"taraz-{stamp}.csv", payload, len(rows)
