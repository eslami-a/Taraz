"""HTTP hardening helpers: security headers, CSP, framing, origin checks, limits.

Telegram Web embeds Mini Apps in an iframe on ``https://web.telegram.org``
(and mobile clients use their own webviews). We therefore:
* allow framing only from Telegram web origins (+ same origin, + the active
  tunnel domain, + any explicitly configured extra ancestors);
* never emit a restrictive ``X-Frame-Options`` (NEVER would break Telegram Web);
* deny framing for all other origins via ``frame-ancestors``.
"""

from __future__ import annotations

import secrets
import time
from urllib.parse import urlsplit

TELEGRAM_FRAME_ORIGINS = (
    "https://web.telegram.org",
    "https://webk.telegram.org",
    "https://weba.telegram.org",
    "https://webz.telegram.org",
)

# Only these resources may be loaded. telegram.org is the official WebApp bridge
# (explicitly permitted); everything else is self-hosted. No external fonts, CDNs,
# analytics or images.
CSP_BASE = (
    "default-src 'self'; "
    "script-src 'self' https://telegram.org; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; "
    "font-src 'self'; "
    "connect-src 'self'; "
    "media-src 'self'; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "form-action 'none'; "
    "frame-src 'none'; "
    "worker-src 'none'; "
    "manifest-src 'self'"
)


class OriginGuard:
    """Validates the request ``Origin`` against an allow-list.

    Requests without an ``Origin`` header (some webviews omit it for
    same-origin GETs) are allowed for safe methods; any unsafe method must
    carry an allowed Origin ("null" is always rejected).
    """

    def __init__(self) -> None:
        self._origins: set[str] = set(TELEGRAM_FRAME_ORIGINS)
        self._suffixes: list[str] = []
        self._local_origins: set[str] = set()
        self._updated = time.time()

    def set_tunnel(self, public_url: str | None, suffixes: tuple[str, ...]) -> None:
        self._origins = set(TELEGRAM_FRAME_ORIGINS)
        self._suffixes = list(suffixes)
        if public_url:
            parts = urlsplit(public_url)
            if parts.scheme == "https" and parts.netloc:
                self._origins.add(f"{parts.scheme}://{parts.netloc}")
        self._updated = time.time()

    def set_local(self, host: str, port: int) -> None:
        self._local_origins = {
            f"http://127.0.0.1:{port}",
            f"http://localhost:{port}",
        }

    def allowed_origin(self, origin: str) -> bool:
        if not origin or origin == "null":
            return False
        if origin in self._origins or origin in self._local_origins:
            return True
        host = urlsplit(origin).hostname or ""
        return any(host == s or host.endswith("." + s) for s in self._suffixes)

    def check(self, origin: str | None, method: str, host_header: str | None) -> bool:
        # GET/HEAD from a top-level navigation may omit Origin. Mutations must
        # present an allowed Origin.
        safe = method in ("GET", "HEAD", "OPTIONS")
        if not origin:
            return safe
        if self.allowed_origin(origin):
            return True
        # Same-origin requests (modern browsers still send Origin for POST).
        if host_header:
            default_ports = {"http": "80", "https": "443"}
            for scheme in ("http", "https"):
                candidate = f"{scheme}://{host_header}"
                if origin == candidate:
                    return True
                # Compare with any explicit default port stripped.
                parts = urlsplit(origin)
                origin_norm = f"{parts.scheme}://{parts.hostname}" + (
                    f":{parts.port}" if parts.port and str(parts.port) != default_ports.get(parts.scheme) else ""
                )
                host_norm = host_header
                if origin_norm == f"{parts.scheme}://{host_norm}":
                    return True
        return False

    def frame_ancestors(self, extra: tuple[str, ...] = ()) -> str:
        values = ["'self'", *sorted(self._origins), *extra]
        seen: list[str] = []
        for v in values:
            if v not in seen:
                seen.append(v)
        return " ".join(seen)


def security_headers(frame_ancestors: str, is_https: bool) -> dict[str, str]:
    headers = {
        "Content-Security-Policy": f"{CSP_BASE}; frame-ancestors {frame_ancestors}",
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
        "Cross-Origin-Opener-Policy": "same-origin",
        "Cache-Control": "no-store",
    }
    if is_https:
        headers["Strict-Transport-Security"] = "max-age=15552000"
    return headers


def new_csrf_token() -> str:
    return secrets.token_urlsafe(24)
