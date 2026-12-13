"""Timezone helpers that work even on Windows without the ``tzdata`` package.

Windows' embedded Python has no system IANA timezone database. We therefore
fall back to a fixed ``Asia/Tehran`` offset (+03:30; Iran abolished daylight
saving time in 2022) when :mod:`zoneinfo` cannot resolve the zone, and to UTC
for unknown zones. The user's zone is stored per user (SQLite) so this is a
rendering/computation concern only.
"""

from __future__ import annotations

from datetime import timedelta, timezone, tzinfo


_FIXED_FALLBACKS: dict[str, timedelta] = {
    "Asia/Tehran": timedelta(hours=3, minutes=30),
    "Asia/Kabul": timedelta(hours=4, minutes=30),
    "Asia/Dubai": timedelta(hours=4),
    "Asia/Istanbul": timedelta(hours=3),
    "Europe/London": timedelta(0),
    "UTC": timedelta(0),
}

_cache: dict[str, tzinfo] = {}


def get_tz(name: str | None) -> tzinfo:
    """Resolve an IANA timezone name to a tzinfo, with graceful degradation."""
    key = (name or "Asia/Tehran").strip()
    if key in _cache:
        return _cache[key]
    resolved: tzinfo
    try:
        from zoneinfo import ZoneInfo

        resolved = ZoneInfo(key)
    except Exception:  # ZoneInfoNotFoundError or platform issues
        resolved = timezone(_FIXED_FALLBACKS.get(key, timedelta(0)), name=key)
    _cache[key] = resolved
    return resolved


def is_known_zone(name: str) -> bool:
    try:
        from zoneinfo import ZoneInfo

        ZoneInfo(name)
        return True
    except Exception:
        return name in _FIXED_FALLBACKS
