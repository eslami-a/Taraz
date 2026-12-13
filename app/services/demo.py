"""Opt-in demo data: deterministic, idempotent, strictly per-user.

The seed generates realistic income/expense rows across three consecutive
**actual Jalali months** ending with the current month (by the user's timezone),
using a deterministic PRNG seeded by ``(telegram_user_id, anchor_month)`` so
automated tests can assert exact totals.

Rules implemented here:
* Only called from an explicit user action in Settings.
* Rows are marked ``is_demo = 1`` with ``demo_seed`` keys ``<run_key>:<n>``.
* Re-running the same seed is a no-op; seeding a different anchor month replaces
  the user's previous demo dataset atomically (never mixes two demo runs).
* Clearing deletes only the calling user's demo rows; real rows are untouched.
* Real transactions never gain the demo marker. Totals can be re-derived from
  :func:`build_plan`, allowing exact report verification in tests.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Any

from app.db.db import Database
from app.lib import jalali

DEMO_NOTE_PREFIX = "نمونه"

# Category names should exist in the user's catalogue (defaults are guaranteed at
# user creation; renamed/missing categories downgrade gracefully to a fallback).
_EXPENSE_PLAN = [
    ("خواربار", 120_000, 950_000, 6),
    ("رستوران و کافه", 80_000, 480_000, 4),
    ("حمل‌ونقل", 30_000, 120_000, 5),
    ("خانه و قبض‌ها", 150_000, 2_400_000, 3),
    ("درمان و سلامت", 90_000, 900_000, 1),
    ("پوشاک", 180_000, 1_600_000, 1),
    ("تفریح و سرگرمی", 60_000, 700_000, 2),
    ("اشتراک و دیجیتال", 49_000, 320_000, 1),
    ("هدیه و کمک", 100_000, 800_000, 1),
    ("سایر هزینه‌ها", 40_000, 300_000, 2),
]
_INCOME_PLAN = [
    ("حقوق و دستمزد", 28_000_000, 45_000_000),
    ("درآمد آزاد", 3_000_000, 12_000_000),
    ("سود و سرمایه", 800_000, 3_500_000),
]
_NOTE_WORDS = [
    "خرید روزانه", "ناهار کاری", "تاکسی", "سوپرمارکت محله", "قهوه",
    "داروخانه", "شارژ اعتبار", "اینترنت ماهانه", "سینما", "کتاب",
    "پوشاک زمستانه", "هدیه تولد", "میوه و سبزی", "نان و شیر", "سرویس دوره‌ای",
]
_INCOME_NOTES = ["واریز حقوق", "پروژه مشتری", "سود سپرده", "درآمد جانبی"]

# Deterministic candidate days inside a month; exercises both month halves.
_DAY_POOL = [1, 2, 3, 5, 7, 8, 10, 12, 14, 15, 17, 19, 21, 22, 24, 26, 27, 28]


@dataclass(frozen=True)
class SeedPlanRow:
    year: int
    month: int
    day: int
    category_name: str
    txn_type: str
    amount_rials: int
    note: str
    key: str

    @property
    def tx_date(self) -> str:
        return f"{self.year:04d}-{self.month:02d}-{self.day:02d}"

    @property
    def month_key(self) -> str:
        return f"{self.year:04d}-{self.month:02d}"


def run_key_for(telegram_user_id: int, anchor_month: str) -> str:
    return f"demo-v1-{telegram_user_id}-{anchor_month}"


def demo_months(anchor_month: str) -> list[tuple[int, int]]:
    y, m = int(anchor_month[:4]), int(anchor_month[5:7])
    out = []
    for delta in (2, 1, 0):  # two months back … anchor month
        yy, mm, _ = jalali.add_months(y, m, 1, -delta)
        out.append((yy, mm))
    return out


def build_plan(telegram_user_id: int, anchor_month: str) -> list[SeedPlanRow]:
    """Deterministic demo rows for the three months ending at ``anchor_month``."""
    y, m = int(anchor_month[:4]), int(anchor_month[5:7])
    if not (1178 <= y <= 1634 and 1 <= m <= 12):
        raise ValueError("ماه نامعتبر است.")
    rng = random.Random(918_273 + telegram_user_id * 31 + y * 12 + m)
    run_key = run_key_for(telegram_user_id, anchor_month)
    plan: list[SeedPlanRow] = []
    n = 0
    for yy, mm in demo_months(anchor_month):
        month_len = jalali.jalali_month_length(yy, mm)
        # Income near the beginning of each month.
        for cat_name, lo_toman, hi_toman in _INCOME_PLAN:
            amount_toman = rng.randint(lo_toman, hi_toman)
            day = min(rng.choice([1, 2, 3]), month_len)
            n += 1
            plan.append(SeedPlanRow(
                yy, mm, day, cat_name, "income", amount_toman * 10,
                f"{DEMO_NOTE_PREFIX} — {rng.choice(_INCOME_NOTES)}",
                f"{run_key}:{n:03d}",
            ))
        days = sorted(rng.sample(_DAY_POOL, k=rng.randint(9, 12)))
        for cat_name, lo_toman, hi_toman, weight in _EXPENSE_PLAN:
            for _ in range(max(1, weight // 2)):
                amount_toman = rng.randint(lo_toman, hi_toman)
                day = min(rng.choice(days), month_len)
                n += 1
                plan.append(SeedPlanRow(
                    yy, mm, day, cat_name, "expense", amount_toman * 10,
                    f"{DEMO_NOTE_PREFIX} — {rng.choice(_NOTE_WORDS)}",
                    f"{run_key}:{n:03d}",
                ))
    return plan


def seed_demo_data(db: Database, user: dict[str, Any], anchor_month: str) -> dict[str, Any]:
    """Insert demo rows for the current user. Idempotent per anchor month."""
    user_id = int(user["id"])
    telegram_user_id = int(user["telegram_user_id"])
    plan = build_plan(telegram_user_id, anchor_month)
    run_key = run_key_for(telegram_user_id, anchor_month)

    with db.tx() as conn:
        existing = conn.execute(
            "SELECT COUNT(*) FROM transactions WHERE user_id = ? AND demo_seed LIKE ?",
            (user_id, run_key + ":%"),
        ).fetchone()[0]
        if existing:
            return {"created": 0, "already_seeded": True, "run_key": run_key,
                    "months": [f"{yy:04d}-{mm:02d}" for yy, mm in demo_months(anchor_month)]}

        # Replace any previous demo dataset for this user atomically.
        conn.execute("DELETE FROM transactions WHERE user_id = ? AND is_demo = 1", (user_id,))
        conn.execute("DELETE FROM demo_seeds WHERE user_id = ?", (user_id,))

        cats = conn.execute(
            "SELECT id, name, type FROM categories WHERE user_id = ?", (user_id,)
        ).fetchall()
        by_name = {(c["name"], c["type"]): c["id"] for c in cats}
        fallback = {
            "expense": next((c["id"] for c in cats if c["type"] == "expense"), None),
            "income": next((c["id"] for c in cats if c["type"] == "income"), None),
        }
        created = 0
        for row in plan:
            cat_id = by_name.get((row.category_name, row.txn_type)) or fallback[row.txn_type]
            if cat_id is None:
                continue
            conn.execute(
                "INSERT INTO transactions(user_id, category_id, type, amount_rials,"
                " tx_date, note, is_demo, demo_seed) VALUES (?, ?, ?, ?, ?, ?, 1, ?)",
                (user_id, cat_id, row.txn_type, row.amount_rials, row.tx_date,
                 row.note, row.key),
            )
            created += 1
        conn.execute(
            "INSERT INTO demo_seeds(user_id, seed_key, anchor_ym, inserted)"
            " VALUES (?, ?, ?, ?)",
            (user_id, run_key, anchor_month, created),
        )
    return {
        "created": created,
        "already_seeded": False,
        "run_key": run_key,
        "months": [f"{yy:04d}-{mm:02d}" for yy, mm in demo_months(anchor_month)],
    }


def clear_demo_data(db: Database, user_id: int) -> int:
    """Delete only this user's demo rows. Returns the number removed."""
    with db.tx() as conn:
        cur = conn.execute(
            "DELETE FROM transactions WHERE user_id = ? AND is_demo = 1", (user_id,)
        )
        removed = cur.rowcount
        conn.execute("DELETE FROM demo_seeds WHERE user_id = ?", (user_id,))
    return int(removed)


def demo_status(db: Database, user_id: int) -> dict[str, Any]:
    with db.connect() as conn:
        count = conn.execute(
            "SELECT COUNT(*) FROM transactions WHERE user_id = ? AND is_demo = 1", (user_id,)
        ).fetchone()[0]
        months = conn.execute(
            "SELECT DISTINCT substr(tx_date, 1, 7) AS m FROM transactions"
            " WHERE user_id = ? AND is_demo = 1 ORDER BY m",
            (user_id,),
        ).fetchall()
        seed = conn.execute(
            "SELECT anchor_ym, created_at FROM demo_seeds WHERE user_id = ?"
            " ORDER BY id DESC LIMIT 1",
            (user_id,),
        ).fetchone()
    return {
        "count": int(count),
        "months": [r["m"] for r in months],
        "anchor_month": seed["anchor_ym"] if seed else None,
        "created_at": seed["created_at"] if seed else None,
    }
