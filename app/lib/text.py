"""Safe text helpers: user content is always treated as plain text."""

from __future__ import annotations

import re
import unicodedata

NOTE_MAX = 300
CATEGORY_NAME_MAX = 40

_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u202a-\u202e\u2066-\u2069]")


def clean_note(raw: str | None) -> str | None:
    """Normalize a note: trim, collapse whitespace, strip control/bidi chars."""
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise ValueError("یادداشت نامعتبر است.")
    text = unicodedata.normalize("NFC", raw)
    text = _CONTROL_RE.sub("", text)
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return None
    if len(text) > NOTE_MAX:
        raise ValueError(f"یادداشت حداکثر {NOTE_MAX} نویسه می‌تواند باشد.")
    return text


def clean_name(raw: str, max_len: int = CATEGORY_NAME_MAX) -> str:
    if not isinstance(raw, str):
        raise ValueError("نام نامعتبر است.")
    text = unicodedata.normalize("NFC", raw)
    text = _CONTROL_RE.sub("", text)
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        raise ValueError("نام نمی‌تواند خالی باشد.")
    if len(text) > max_len:
        raise ValueError(f"نام حداکثر {max_len} نویسه می‌تواند باشد.")
    return text


def strip_for_log(value: str, limit: int = 80) -> str:
    """Never log raw user content; this is for short labels only."""
    s = _CONTROL_RE.sub("", str(value)).replace("\n", " ")
    return s[:limit]
