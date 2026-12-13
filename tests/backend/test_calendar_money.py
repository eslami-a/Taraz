"""Jalali calendar and money unit tests (acceptance criterion 8)."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from app.lib import jalali, money


# ------------------------------------------------------------------ calendar
KNOWN_PAIRS = [
    ((1403, 1, 1), (2024, 3, 20)),
    ((1403, 12, 30), (2025, 3, 20)),
    ((1404, 1, 1), (2025, 3, 21)),
    ((1400, 1, 1), (2021, 3, 21)),
    ((1399, 12, 30), (2021, 3, 20)),
    ((1395, 12, 30), (2017, 3, 20)),
    ((1402, 10, 11), (2024, 1, 1)),
    ((1348, 10, 11), (1970, 1, 1)),
    ((1402, 7, 1), (2023, 9, 23)),
]


@pytest.mark.parametrize("j,g", KNOWN_PAIRS)
def test_known_conversions(j, g):
    assert jalali.jalali_to_gregorian(*j) == g
    assert jalali.gregorian_to_jalali(*g) == j


def test_roundtrip_20_years():
    d = date(2015, 1, 1)
    while d < date(2035, 1, 1):
        j = jalali.date_to_jalali(d)
        assert jalali.jalali_to_gregorian(*j) == (d.year, d.month, d.day)
        d += timedelta(days=1)


def test_leap_years_and_month_lengths():
    assert jalali.jalali_leap(1399)
    assert jalali.jalali_leap(1403)
    assert not jalali.jalali_leap(1404)
    assert jalali.jalali_month_length(1403, 12) == 30
    assert jalali.jalali_month_length(1404, 12) == 29
    assert jalali.jalali_month_length(1404, 1) == 31
    assert jalali.jalali_month_length(1404, 7) == 30


def test_impossible_dates_rejected():
    assert jalali.parse_ymd("1404-12-30") is None  # 1404 is not leap
    assert jalali.parse_ymd("1403-12-30") is not None
    assert jalali.parse_ymd("1404-13-01") is None
    assert jalali.parse_ymd("1404-07-31") is None
    assert jalali.parse_ymd("1404-06-31") is not None
    assert jalali.parse_ymd("not-a-date") is None
    assert jalali.parse_ymd("۱۴۰۴-۰۱-۰۱") is None  # Persian digits not accepted in storage format


def test_year_boundary_and_navigation():
    assert jalali.add_days(1403, 12, 30, 1) == (1404, 1, 1)
    assert jalali.add_days(1404, 1, 1, -1) == (1403, 12, 30)
    assert jalali.prev_month(1404, 1) == (1403, 12)
    assert jalali.next_month(1403, 12) == (1404, 1)
    assert jalali.add_months(1403, 6, 31, 6) == (1403, 12, 30)


def test_weekday_index():
    # 1403-10-11 = 2024-12-31, a Tuesday → index 3 (Saturday = 0 .. Friday = 6)
    assert jalali.weekday_index(1403, 10, 11) == 3
    # 1403-01-01 = 2024-03-20, a Wednesday → index 4
    assert jalali.weekday_index(1403, 1, 1) == 4
    # 1405-09-22 = today's date in the app's seeded world (2026-12-13, a Sunday) → 1
    from datetime import date
    wd = (date(2026, 12, 13).weekday() + 2) % 7
    assert jalali.weekday_index(1405, 9, 22) == wd


# --------------------------------------------------------------------- money
def test_parse_persian_arabic_latin_digits():
    assert money.parse_positive_int("۲۵۰٬۰۰۰") == 250_000
    assert money.parse_positive_int("٢٥٠٠٠٠") == 250_000
    assert money.parse_positive_int("250,000") == 250_000
    assert money.parse_positive_int("250 000") == 250_000
    assert money.parse_positive_int(" ۱۲۳ ") == 123


@pytest.mark.parametrize("bad", ["0", "-5", "+5", "1.5", "abc", "", "0.0", "١٢٣٫٤", "１２３４"])
def test_parse_rejections(bad):
    with pytest.raises(ValueError):
        money.parse_positive_int(bad)


def test_reject_fractions_and_overflow():
    with pytest.raises(ValueError):
        money.parse_positive_int("1.5")
    with pytest.raises(ValueError):
        money.parse_positive_int(str(money.MAX_AMOUNT_RIALS + 1))
    with pytest.raises(ValueError):
        money.parse_positive_int("9" * 30)
    with pytest.raises(ValueError):
        money.toman_to_rials(10_000_000_000_001)


def test_toman_rial_exact_conversion():
    assert money.toman_to_rials(250_000) == 2_500_000
    assert money.toman_to_rials(1) == 10


def test_non_divisible_by_10_display_keeps_precision():
    # 1,234,567 rials is not divisible by 10 → show one decimal in toman.
    assert money.amount_for_display(1_234_567, "toman") == "۱۲۳٬۴۵۶٫۷"
    assert money.amount_for_display(1_234_567, "rial") == "۱٬۲۳۴٬۵۶۷"
    assert money.amount_for_display(2_500_000, "toman") == "۲۵۰٬۰۰۰"
    # Round trip through the editing helpers is exact.
    whole, tenth = money.rands_to_units(1_234_567, "toman")
    assert money.rials_from_tenths(whole, tenth, "toman") == 1_234_567


def test_max_amount_boundary():
    assert money.parse_positive_int(str(money.MAX_AMOUNT_RIALS)) == money.MAX_AMOUNT_RIALS
    assert money.amount_for_display(money.MAX_AMOUNT_RIALS, "toman")
