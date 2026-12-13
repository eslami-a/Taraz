"""Stateless signed sessions (HMAC-SHA256), no server-side session store.

Token layout::

    v1.<base64url(payload_json)>.<hex_hmac>

Payload: ``{"uid": <internal user id>, "tg": <telegram id>, "iat": ts, "exp": ts}``

* Signed with a random per-installation secret (``runtime/session.key``, 0600).
* Sent as a ``SameSite=Lax; HttpOnly; Secure(when applicable)`` cookie. Inside
  Telegram (iframe on ``web.telegram.org`` / ``*.telegram.org``) the cookie is
  third-party; browsers with third-party-cookie blocking ignore it, so the
  frontend *also* keeps the token in ``sessionStorage`` and sends it as a
  ``Bearer`` header. Authorization is always the verified token — never a body
  field.
* Expiry (default 24 h) is enforced server-side on every request. Expired or
  tampered tokens receive ``401 auth_expired`` and the UI asks the user to
  reopen the Mini App (a fresh, signed ``initData`` renews the session).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from dataclasses import dataclass
from pathlib import Path

TOKEN_VERSION = "v1"


class SessionError(Exception):
    def __init__(self, code: str, message_fa: str = "") -> None:
        super().__init__(code)
        self.code = code
        self.message_fa = message_fa


@dataclass(frozen=True)
class SessionClaims:
    user_id: int
    telegram_user_id: int
    issued_at: int
    expires_at: int


def load_or_create_secret(path: Path) -> bytes:
    """Load the HMAC key or create one (0600). Never included in the ZIP."""
    if path.exists():
        data = path.read_bytes().strip()
        if len(data) >= 32:
            return data
    path.parent.mkdir(parents=True, exist_ok=True)
    secret = secrets.token_bytes(48)
    path.write_bytes(secret)
    try:
        os.chmod(path, 0o600)
    except OSError:  # e.g. Windows ignores POSIX modes
        pass
    return secret


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64d(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + padding)


class SessionManager:
    def __init__(self, secret: bytes, ttl_seconds: int = 86400) -> None:
        if len(secret) < 32:
            raise ValueError("session secret too short")
        self._secret = secret
        self.ttl_seconds = ttl_seconds

    def _sign(self, payload_b64: str) -> str:
        return hmac.new(self._secret, payload_b64.encode("ascii"), hashlib.sha256).hexdigest()

    def issue(self, user_id: int, telegram_user_id: int, now: int | None = None) -> tuple[str, int]:
        issued = int(now if now is not None else time.time())
        exp = issued + self.ttl_seconds
        payload = {"uid": user_id, "tg": telegram_user_id, "iat": issued, "exp": exp}
        payload_b64 = _b64e(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
        return f"{TOKEN_VERSION}.{payload_b64}.{self._sign(payload_b64)}", exp

    def verify(self, token: str | None, now: int | None = None) -> SessionClaims:
        if not token or not isinstance(token, str) or len(token) > 2048:
            raise SessionError("missing", "نشست پیدا نشد؛ مینی‌اپ را دوباره باز کنید.")
        parts = token.split(".")
        if len(parts) != 3 or parts[0] != TOKEN_VERSION:
            raise SessionError("malformed", "نشست نامعتبر است؛ مینی‌اپ را دوباره باز کنید.")
        payload_b64, signature = parts[1], parts[2]
        if not hmac.compare_digest(self._sign(payload_b64), signature):
            raise SessionError("bad_signature", "نشست نامعتبر است؛ مینی‌اپ را دوباره باز کنید.")
        try:
            payload = json.loads(_b64d(payload_b64))
            uid = int(payload["uid"])
            tg = int(payload["tg"])
            iat = int(payload["iat"])
            exp = int(payload["exp"])
        except (ValueError, KeyError, TypeError, json.JSONDecodeError):
            raise SessionError("malformed", "نشست نامعتبر است؛ مینی‌اپ را دوباره باز کنید.") from None
        current = int(now if now is not None else time.time())
        if exp <= current or iat > current + 300 or uid <= 0 or tg <= 0:
            raise SessionError("expired", "نشست منقضی شده؛ لطفاً مینی‌اپ را ببندید و دوباره باز کنید.")
        return SessionClaims(user_id=uid, telegram_user_id=tg, issued_at=iat, expires_at=exp)
