"""Jalali (Solar Hijri) calendar conversions — pure Python, no dependencies.

Implementation based on the well-known integer algorithm by Kazimierz M. Borkowski
("The Persian calendar for 3000 years", 1996), the same algorithm used by many
production libraries (e.g. jalaali-js). It is valid for the years 1178–1634 Jalali
(~1799–2256 CE) which comfortably covers this application.

Conventions
-----------
* A Jalali date is the tuple ``(year, month, day)`` with month 1..12, day 1..31.
* Months 1–6 have 31 days, months 7–11 have 30 days, month 12 has 29 or 30 days.
* Weekday index used in the UI: 0 = شنبه (Saturday) ... 6 = جمعه (Friday).
* All conversions are pure integer arithmetic — never floating point for dates.

The app stores transaction dates as calendar dates ``YYYY-MM-DD`` in the Jalali
calendar (the user's calendar) plus a separate UTC timestamp for "created at" and
for ordering.  Reports group by the Jalali calendar date directly — no timezone
round-trips that could shift a stored date to a neighbouring day.
"""

from __future__ import annotations

from datetime import date, timedelta

_MIN_YEAR = 1178
_MAX_YEAR = 1634

PERSIAN_MONTHS = [
    "فروردین",
    "اردیبهشت",
    "خرداد",
    "تیر",
    "مرداد",
    "شهریور",
    "مهر",
    "آبان",
    "آذر",
    "دی",
    "بهمن",
    "اسفند",
]

# 0 = Saturday ... 6 = Friday (the week starts on Saturday in Iran).
WEEKDAY_NAMES = [
    "شنبه",
    "یک‌شنبه",
    "دوشنبه",
    "سه‌شنبه",
    "چهارشنبه",
    "پنج‌شنبه",
    "جمعه",
]
WEEKDAY_SHORT = ["ش", "ی", "د", "س", "چ", "پ", "ج"]


def _div(a: int, b: int) -> int:
    """Integer division truncating toward zero (matches the paper's algorithm)."""
    return a // b if a * b >= 0 else -(-a // b)


def _j2g_raw(jy: int, jm: int, jd: int) -> tuple[int, int, int]:
    """Unvalidated Jalali → Gregorian computation (core of Borkowski's algorithm)."""
    jy2 = jy + 1595
    days = (
        -355668
        + 365 * jy2
        + _div(jy2, 33) * 8
        + _div(jy2 % 33 + 3, 4)
        + jd
        + (jm - 1) * 31
        - _div(jm, 7) * (jm - 7)
    )
    gy = 400 * _div(days, 146097)
    days %= 146097
    if days > 36524:
        days -= 1
        gy += 100 * _div(days, 36524)
        days %= 36524
        if days >= 365:
            days += 1
    gy += 4 * _div(days, 1461)
    days %= 1461
    if days > 365:
        gy += _div(days - 1, 365)
        days = (days - 1) % 365
    gd = days + 1
    leap = (gy % 4 == 0 and gy % 100 != 0) or (gy % 400 == 0)
    sal_a = [0, 31, 29 if leap else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    gm = 1
    while gm <= 12:
        if gd <= sal_a[gm]:
            break
        gd -= sal_a[gm]
        gm += 1
    return gy, gm, gd


def jalali_leap(year: int) -> bool:
    """Return True if the given Jalali year is a leap year (Esfand has 30 days)."""
    if not (_MIN_YEAR <= year <= _MAX_YEAR):
        return False
    gy, gm, gd = _j2g_raw(year, 12, 30)
    back = gregorian_to_jalali(gy, gm, gd)
    # In a non-leap year, (year, 12, 30) rolls over to the next year's Farvardin 1.
    return back == (year, 12, 30)


def jalali_month_length(year: int, month: int) -> int:
    if not 1 <= month <= 12:
        raise ValueError("month out of range")
    if month <= 6:
        return 31
    if month <= 11:
        return 30
    return 30 if jalali_leap(year) else 29


def jalali_is_valid(year: int, month: int, day: int) -> bool:
    if not (_MIN_YEAR <= year <= _MAX_YEAR):
        return False
    if not (1 <= month <= 12):
        return False
    if not (1 <= day <= jalali_month_length(year, month)):
        return False
    return True


def jalali_to_gregorian(jy: int, jm: int, jd: int) -> tuple[int, int, int] | None:
    """Convert a Jalali date to a Gregorian (year, month, day). None if invalid."""
    if not jalali_is_valid(jy, jm, jd):
        return None
    return _j2g_raw(jy, jm, jd)


def gregorian_to_jalali(gy: int, gm: int, gd: int) -> tuple[int, int, int] | None:
    """Convert a Gregorian date to Jalali. Returns None for invalid input."""
    try:
        date(gy, gm, gd)  # validates the Gregorian date
    except (ValueError, TypeError):
        return None
    g_d_m = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    gy2 = gy + 1 if gm > 2 else gy
    days = (
        355666
        + 365 * gy
        + _div(gy2 + 3, 4)
        - _div(gy2 + 99, 100)
        + _div(gy2 + 399, 400)
        + gd
        + g_d_m[gm - 1]
    )
    jy = -1595 + 33 * _div(days, 12053)
    days %= 12053
    jy += 4 * _div(days, 1461)
    days %= 1461
    if days > 365:
        jy += _div(days - 1, 365)
        days = (days - 1) % 365
    if days < 186:
        jm = 1 + _div(days, 31)
        jd = 1 + days % 31
    else:
        jm = 7 + _div(days - 186, 30)
        jd = 1 + (days - 186) % 30
    return jy, jm, jd


def jalali_to_date(jy: int, jm: int, jd: int) -> date | None:
    """Convert a Jalali date to a :class:`datetime.date` (Gregorian)."""
    g = jalali_to_gregorian(jy, jm, jd)
    if g is None:
        return None
    return date(*g)


def date_to_jalali(d: date) -> tuple[int, int, int]:
    res = gregorian_to_jalali(d.year, d.month, d.day)
    assert res is not None
    return res


def add_days(jy: int, jm: int, jd: int, delta: int) -> tuple[int, int, int]:
    """Add ``delta`` days to a Jalali date, crossing month/year boundaries correctly."""
    d = jalali_to_date(jy, jm, jd)
    if d is None:
        raise ValueError("invalid jalali date")
    return date_to_jalali(d + timedelta(days=delta))


def add_months(jy: int, jm: int, jd: int, delta: int) -> tuple[int, int, int]:
    """Add ``delta`` months; the day is clamped to the target month's length."""
    total = (jy * 12 + (jm - 1)) + delta
    ny, nm0 = divmod(total, 12)
    nm = nm0 + 1
    nd = min(jd, jalali_month_length(ny, nm))
    return ny, nm, nd


def prev_month(jy: int, jm: int) -> tuple[int, int]:
    return add_months(jy, jm, 1, -1)[:2]


def next_month(jy: int, jm: int) -> tuple[int, int]:
    return add_months(jy, jm, 1, 1)[:2]


def month_bounds(jy: int, jm: int) -> tuple[str, str]:
    """Return (first_day, last_day) as ISO date strings ``YYYY-MM-DD``."""
    return (
        f"{jy:04d}-{jm:02d}-01",
        f"{jy:04d}-{jm:02d}-{jalali_month_length(jy, jm):02d}",
    )


def weekday_index(jy: int, jm: int, jd: int) -> int:
    """0 = Saturday ... 6 = Friday for the given Jalali date."""
    d = jalali_to_date(jy, jm, jd)
    if d is None:
        raise ValueError("invalid jalali date")
    return (d.weekday() + 2) % 7  # Python Monday=0 → Saturday=0


def parse_ymd(s: str) -> tuple[int, int, int] | None:
    """Parse ``YYYY-MM-DD`` strictly. Returns None when malformed or impossible."""
    if not isinstance(s, str) or len(s) != 10 or s[4] != "-" or s[7] != "-":
        return None
    # ASCII digits only: storage format is canonical; localized input is converted
    # at the edge (frontend / API layer) before reaching this parser.
    if not (s[0:4].isascii() and s[0:4].isdigit()
            and s[5:7].isascii() and s[5:7].isdigit()
            and s[8:10].isascii() and s[8:10].isdigit()):
        return None
    y, m, d = int(s[0:4]), int(s[5:7]), int(s[8:10])
    if not jalali_is_valid(y, m, d):
        return None
    return y, m, d


def format_ymd(jy: int, jm: int, jd: int) -> str:
    return f"{jy:04d}-{jm:02d}-{jd:02d}"


def today_jalali_in_tz(tz) -> tuple[int, int, int]:
    """Today's Jalali date in the given :class:`zoneinfo.ZoneInfo` timezone."""
    from datetime import datetime

    d = datetime.now(tz).date()
    return date_to_jalali(d)
