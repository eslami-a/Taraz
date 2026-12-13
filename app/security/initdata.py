"""Server-side validation of Telegram Mini App ``initData``.

Implements the official algorithm:
    secret_key = HMAC_SHA256(key="WebAppData", msg=bot_token)
    data_check_string = "\\n".join(sorted("k=v" for fields except hash))
    expected = HMAC_SHA256(key=secret_key, msg=data_check_string)
    valid ⇔ hex(expected) == hash   (constant-time comparison)

Hardening on top of the documented flow:
* ``hash`` must be 64 hex chars and compared with :func:`hmac.compare_digest`.
* Duplicate keys anywhere in the raw query string are rejected.
* ``auth_date`` must be a plausible integer within the freshness window and not
  in the future.
* The user object must contain a positive integer ``id``.
* Raw ``initData`` is never logged, stored, or placed in a URL.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from urllib.parse import parse_qsl

_MAX_INIT_DATA_LEN = 8192


class InitDataError(Exception):
    def __init__(self, code: str, message_fa: str) -> None:
        super().__init__(code)
        self.code = code
        self.message_fa = message_fa


@dataclass(frozen=True)
class TelegramIdentity:
    user_id: int
    username: str | None
    first_name: str | None
    last_name: str | None
    language_code: str | None
    auth_date: int
    is_premium: bool = False


def _secret_key(bot_token: str) -> bytes:
    return hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()


def validate_init_data(
    raw: str | None,
    bot_token: str,
    max_age_seconds: int = 86400,
    now: int | None = None,
) -> TelegramIdentity:
    """Validate raw ``initData`` and return the verified identity.

    Raises :class:`InitDataError` with a Persian message on any failure.
    """
    if not raw or not isinstance(raw, str):
        raise InitDataError("missing", "اطلاعات ورود تلگرام دریافت نشد؛ لطفاً مینی‌اپ را دوباره باز کنید.")
    if len(raw) > _MAX_INIT_DATA_LEN:
        raise InitDataError("too_long", "اطلاعات ورود بیش از حد بزرگ است.")

    pairs = parse_qsl(raw, keep_blank_values=True, strict_parsing=False)
    seen: set[str] = set()
    fields: dict[str, str] = {}
    for key, value in pairs:
        if key in seen:
            raise InitDataError("duplicate_key", "اطلاعات ورود نامعتبر است (کلید تکراری).")
        seen.add(key)
        fields[key] = value

    received_hash = fields.pop("hash", None)
    if not received_hash or len(received_hash) != 64:
        raise InitDataError("no_hash", "امضای ورود تلگرام نامعتبر است.")
    try:
        bytes.fromhex(received_hash)
    except ValueError:
        raise InitDataError("bad_hash", "امضای ورود تلگرام نامعتبر است.") from None

    data_check_string = "\n".join(f"{k}={fields[k]}" for k in sorted(fields))
    expected = hmac.new(
        _secret_key(bot_token), data_check_string.encode("utf-8"), hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(expected, received_hash):
        raise InitDataError("bad_signature", "اعتبارسنجی تلگرام ناموفق بود؛ مینی‌اپ را دوباره باز کنید.")

    auth_date_raw = fields.get("auth_date")
    if not auth_date_raw or not auth_date_raw.isdigit():
        raise InitDataError("no_auth_date", "تاریخ ورود تلگرام نامعتبر است.")
    auth_date = int(auth_date_raw)
    current = now if now is not None else int(time.time())
    if auth_date > current + 300:
        raise InitDataError("future_auth_date", "تاریخ ورود تلگرام نامعتبر است.")
    if current - auth_date > max_age_seconds:
        raise InitDataError(
            "expired",
            "نشست منقضی شده است؛ لطفاً مینی‌اپ را ببندید و دوباره باز کنید.",
        )

    user_raw = fields.get("user")
    if not user_raw:
        raise InitDataError("no_user", "اطلاعات کاربر تلگرام موجود نیست.")
    try:
        user = json.loads(user_raw)
    except (json.JSONDecodeError, TypeError):
        raise InitDataError("bad_user", "اطلاعات کاربر تلگرام نامعتبر است.") from None
    if not isinstance(user, dict):
        raise InitDataError("bad_user", "اطلاعات کاربر تلگرام نامعتبر است.")
    uid = user.get("id")
    if not isinstance(uid, int) or isinstance(uid, bool) or uid <= 0 or uid > 2**52:
        raise InitDataError("bad_user_id", "شناسه کاربر تلگرام نامعتبر است.")

    def opt_str(v, limit: int) -> str | None:
        if v is None:
            return None
        s = str(v).strip()
        return s[:limit] if s else None

    if user.get("is_bot") is True:
        raise InitDataError("bot_user", "حساب ربات نمی‌تواند وارد شود.")

    return TelegramIdentity(
        user_id=uid,
        username=opt_str(user.get("username"), 64),
        first_name=opt_str(user.get("first_name"), 64),
        last_name=opt_str(user.get("last_name"), 64),
        language_code=opt_str(user.get("language_code"), 16),
        auth_date=auth_date,
        is_premium=bool(user.get("is_premium", False)),
    )
