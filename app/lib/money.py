"""Strict integer money handling. All stored values are integer **rials**.

Rules
-----
* 1 toman = 10 rials (exact).
* Amounts must be positive integers within ``MAX_AMOUNT_RIALS``.
* Fractions, signs, malformed or oversized inputs are rejected — never rounded.
* Persian (۰-۹), Arabic-Indic (٠-٩) and Latin digits are accepted for *input*.
* Display: in toman mode an amount not divisible by 10 is shown with one
  decimal place (e.g. 1,234,567 rials → «۱۲۳٬۴۵۶٫۷ تومان») — precision is
  retained, never silently rounded.
"""

from __future__ import annotations

import re

MAX_AMOUNT_RIALS = 100_000_000_000_000  # 100 trillion rials (~10 trillion toman)

_PERSIAN = "۰۱۲۳۴۵۶۷۸۹"
_ARABIC = "٠١٢٣٤٥٦٧٨٩"
_DIGIT_MAP = {ord(c): str(i) for i, c in enumerate(_PERSIAN)}
_DIGIT_MAP.update({ord(c): str(i) for i, c in enumerate(_ARABIC)})

# Characters commonly pasted as thousands/grouping separators.
_SEPARATORS = "٬,\u200c\u200f\u200e  \u00a0‎‏"

_GROUP_ERROR = "مبلغ باید یک عدد صحیح و بزرگ‌تر از صفر باشد."


def normalize_digits(text: str) -> str:
    """Convert Persian and Arabic-Indic digits to Latin digits."""
    if not isinstance(text, str):
        raise TypeError("text must be a string")
    return text.translate(_DIGIT_MAP)


def parse_positive_int(raw, max_value: int = MAX_AMOUNT_RIALS) -> int:
    """Parse a positive integer from user input. Raises ``ValueError`` otherwise."""
    if raw is None:
        raise ValueError(_GROUP_ERROR)
    text = normalize_digits(str(raw)).strip()
    if not text:
        raise ValueError(_GROUP_ERROR)
    # Strip grouping separators; anything else (dots, letters, signs) is invalid.
    text = text.replace("٬", "").replace(",", "").replace("\u200c", "")
    text = text.replace(" ", "").replace("\u00a0", "").replace("\u200f", "").replace("\u200e", "")
    if not re.fullmatch(r"[0-9]+", text):
        raise ValueError(_GROUP_ERROR)
    # Reject absurd lengths before int() to avoid pathological parsing.
    if len(text) > 18:
        raise ValueError("مبلغ واردشده بیش از حد بزرگ است.")
    value = int(text)
    if value <= 0:
        raise ValueError(_GROUP_ERROR)
    if value > max_value:
        raise ValueError("مبلغ واردشده بیش از حد بزرگ است.")
    return value


def toman_to_rials(toman: int) -> int:
    """Exact conversion toman → rials. Rejects non-integers and overflow."""
    if not isinstance(toman, int) or isinstance(toman, bool):
        raise ValueError(_GROUP_ERROR)
    if toman <= 0:
        raise ValueError(_GROUP_ERROR)
    rials = toman * 10
    if rials > MAX_AMOUNT_RIALS:
        raise ValueError("مبلغ واردشده بیش از حد بزرگ است.")
    return rials


def rands_to_units(amount_rials: int, currency: str) -> tuple[int, int]:
    """Split integer rials into (whole_units, fractional_tenth) for display.

    In toman mode, whole = rials // 10 and tenth = rials % 10 (0..9).
    In rial mode the fraction is always 0.
    """
    if currency == "rial":
        return amount_rials, 0
    if currency == "toman":
        return amount_rials // 10, amount_rials % 10
    raise ValueError("unknown currency")


def rials_from_tenths(whole_units: int, tenth: int, currency: str) -> int:
    """Inverse of :func:`rands_to_units` — used when editing an amount."""
    if currency == "rial":
        if tenth:
            raise ValueError("ریال کسر ندارد.")
        return whole_units
    return whole_units * 10 + tenth


_FA_DIGITS = "۰۱۲۳۴۵۶۷۸۹"


def to_persian_digits(text: str) -> str:
    """Latin digits → Persian digits (۰-۹)."""
    return "".join(_FA_DIGITS[int(ch)] if ch.isdigit() else ch for ch in text)


def format_number_fa(value: int, use_grouping: bool = True) -> str:
    """Format a non-negative integer with Persian digits and ٬ grouping."""
    if not isinstance(value, int):
        raise TypeError("value must be int")
    if value < 0:
        raise ValueError("negative value")
    s = f"{value:,}" if use_grouping else str(value)
    s = s.replace(",", "٬")
    return to_persian_digits(s)


def amount_for_display(amount_rials: int, currency: str) -> str:
    """Human-facing amount *without* the currency word.

    Uses «٫» as the decimal separator. In toman mode, non-divisible-by-10 rial
    values keep a single decimal digit instead of being rounded.
    """
    whole, tenth = rands_to_units(amount_rials, currency)
    if tenth == 0:
        return format_number_fa(whole)
    return format_number_fa(whole) + "٫" + to_persian_digits(str(tenth))


def currency_label(currency: str) -> str:
    return "تومان" if currency == "toman" else "ریال"


def format_money(amount_rials: int, currency: str, with_label: bool = True) -> str:
    text = amount_for_display(amount_rials, currency)
    if with_label:
        return f"{text} {currency_label(currency)}"
    return text


def signed_label(txn_type: str) -> str:
    return "+" if txn_type == "income" else "−"
