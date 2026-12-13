"""HTTP application for Taraz — stdlib only, loopback-bound, Telegram-iframe safe.

Structure: a thin request/response layer on :mod:`http.server`, a declarative
route table, auth middleware (session token), origin/CSRF guards, per-IP rate
limits, bounded request bodies, and safe static file serving.
"""

from __future__ import annotations

import json
import logging
import mimetypes
import re
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, urlsplit

from app.config import Config
from app.db.db import Database
from app.security.http_security import OriginGuard, security_headers
from app.security.session import SessionError, SessionManager
from app.services import demo as demo_service
from app.services import export as export_service
from app.services import reports as reports_service
from app.services import transactions as txn_service
from app.services import users as user_service
from app.services import categories as cat_service
from app.services.catalog import ALLOWED_COLORS, ALLOWED_ICONS
from app.lib import jalali, money
from app.lib.money import parse_positive_int, toman_to_rials, MAX_AMOUNT_RIALS

log = logging.getLogger("taraz.http")
access_log = logging.getLogger("taraz.access")

SESSION_COOKIE = "taraz_session"
DEMO_TELEGRAM_ID = 10_000_000_001  # reserved local demo account — not a real Telegram user


# --------------------------------------------------------------------------- types
@dataclass
class Request:
    method: str
    path: str
    query: dict[str, list[str]]
    headers: dict[str, str]
    client_ip: str
    body: bytes
    params: dict[str, str] = field(default_factory=dict)
    user: dict[str, Any] | None = None
    session_claims: Any = None

    @property
    def json(self) -> dict[str, Any]:
        if not self.body:
            return {}
        try:
            data = json.loads(self.body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ApiError(400, "bad_json", "داده ارسالی نامعتبر است.") from exc
        if not isinstance(data, dict):
            raise ApiError(400, "bad_json", "داده ارسالی نامعتبر است.")
        return data

    def q(self, name: str, default: str | None = None) -> str | None:
        values = self.query.get(name)
        return values[0] if values else default


@dataclass
class Response:
    status: int = 200
    body: bytes = b""
    content_type: str = "application/json; charset=utf-8"
    headers: dict[str, str] = field(default_factory=dict)


class ApiError(Exception):
    def __init__(self, status: int, code: str, message_fa: str) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
        self.message_fa = message_fa


def json_response(data: Any, status: int = 200, headers: dict[str, str] | None = None) -> Response:
    return Response(
        status=status,
        body=json.dumps(data, ensure_ascii=False).encode("utf-8"),
        headers=headers or {},
    )


# ------------------------------------------------------------------- rate limiting
class RateLimiter:
    def __init__(self) -> None:
        self._events: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str, limit: int, window: float = 60.0) -> bool:
        now = time.monotonic()
        with self._lock:
            bucket = self._events.setdefault(key, deque())
            while bucket and now - bucket[0] > window:
                bucket.popleft()
            if len(bucket) >= limit:
                return False
            bucket.append(now)
            if len(self._events) > 5000:  # bound memory
                for k in list(self._events)[:1000]:
                    if not self._events[k]:
                        self._events.pop(k, None)
            return True


# ------------------------------------------------------------------------- app
class TarazApp:
    """Holds shared state; the HTTP handler delegates here."""

    def __init__(
        self,
        config: Config,
        db: Database,
        sessions: SessionManager,
        status: dict[str, Any] | None = None,
    ) -> None:
        self.config = config
        self.db = db
        self.sessions = sessions
        self.origin_guard = OriginGuard()
        self.rate = RateLimiter()
        self.started_at = time.time()
        self.status = status or {}
        self._routes: list[tuple[str, re.Pattern[str], str, Callable[[TarazApp, Request], Response]]] = []
        self._register_routes()

    # ------------------------------------------------------------- utilities
    def _route(self, method: str, pattern: str, name: str, needs_auth: bool = True):
        compiled = re.compile("^" + pattern + "$")

        def register(fn: Callable[[TarazApp, Request], Response]):
            self._routes.append((method, compiled, name, self._wrap(name, needs_auth, fn)))
            return fn

        return register

    def _wrap(self, name: str, needs_auth: bool,
              fn: Callable[[TarazApp, Request], Response]) -> Callable[[TarazApp, Request], Response]:
        def wrapped(app: TarazApp, req: Request) -> Response:
            if needs_auth:
                app._authenticate(req)
            return fn(app, req)
        wrapped.__name__ = name
        return wrapped

    def _authenticate(self, req: Request) -> None:
        token = None
        auth = req.headers.get("authorization", "")
        if auth.lower().startswith("bearer "):
            token = auth[7:].strip()
        if not token:
            cookie = req.headers.get("cookie", "")
            m = re.search(r"(?:^|;\s*)" + SESSION_COOKIE + r"=([^;]+)", cookie)
            if m:
                token = m.group(1)
        try:
            claims = self.sessions.verify(token)
        except SessionError as exc:
            raise ApiError(401, exc.code, exc.message_fa or "نشست نامعتبر است.") from exc
        user = user_service.get_user_by_internal_id(self.db, claims.user_id)
        if user is None or int(user["telegram_user_id"]) != claims.telegram_user_id:
            raise ApiError(401, "unknown_user", "حساب کاربری پیدا نشد؛ مینی‌اپ را دوباره باز کنید.")
        req.user = user
        req.session_claims = claims

    def _user(self, req: Request) -> dict[str, Any]:
        assert req.user is not None
        return req.user

    def _today(self, req: Request) -> tuple[int, int, int]:
        from app.lib import tzutil

        return jalali.today_jalali_in_tz(tzutil.get_tz(self._user(req)["timezone"]))

    # --------------------------------------------------------------- dispatch
    def handle(self, req: Request) -> Response:
        # Global guards -----------------------------------------------------
        if not self.origin_guard.check(
            req.headers.get("origin"), req.method, req.headers.get("host")
        ):
            return json_response(
                {"error": {"code": "origin_rejected", "message": "مبدأ درخواست مجاز نیست."}},
                status=403,
            )
        if req.method in ("POST", "PATCH", "PUT", "DELETE"):
            if req.headers.get("x-taraz-client") != "web":
                return json_response(
                    {"error": {"code": "csrf", "message": "درخواست نامعتبر است."}}, status=403
                )

        if req.method in ("POST", "PATCH", "PUT", "DELETE"):
            limit = self.config.security.write_rate_limit_per_minute
            if not self.rate.allow(f"w:{req.client_ip}", limit):
                return json_response(
                    {"error": {"code": "rate_limited", "message": "تعداد درخواست‌ها زیاد است؛ کمی صبر کنید."}},
                    status=429,
                    headers={"Retry-After": "30"},
                )

        for method, compiled, name, fn in self._routes:
            if method != req.method:
                continue
            m = compiled.match(req.path)
            if not m:
                continue
            req.params = m.groupdict()
            try:
                return fn(self, req)
            except ApiError as exc:
                return json_response(
                    {"error": {"code": exc.code, "message": exc.message_fa}},
                    status=exc.status,
                )
            except (txn_service.NotFound, user_service.UserNotFound):
                return json_response(
                    {"error": {"code": "not_found", "message": "موردی پیدا نشد."}}, status=404
                )
            except (ValueError, cat_service.CategoryError, txn_service.TransactionError,
                    user_service.SettingsError) as exc:
                message = str(exc) if str(exc) else "درخواست نامعتبر است."
                if not _looks_persian(message):
                    message = "درخواست نامعتبر است."
                return json_response({"error": {"code": "invalid", "message": message}}, status=400)
        return json_response(
            {"error": {"code": "not_found", "message": "مسیر پیدا نشد."}}, status=404
        )

    # ---------------------------------------------------------------- routes
    def _register_routes(self) -> None:
        r = self._route

        r("GET", r"/api/health", "health", needs_auth=False)(_h_health)
        r("POST", r"/api/auth", "auth", needs_auth=False)(_h_auth)
        r("POST", r"/api/auth/logout", "logout", needs_auth=False)(_h_logout)
        r("GET", r"/api/me", "me", needs_auth=True)(_h_me)

        r("GET", r"/api/dashboard", "dashboard", needs_auth=True)(_h_dashboard)
        r("GET", r"/api/reports", "reports", needs_auth=True)(_h_reports)

        r("POST", r"/api/transactions", "txn_create", needs_auth=True)(_h_txn_create)
        r("GET", r"/api/transactions", "txn_list", needs_auth=True)(_h_txn_list)
        r("GET", r"/api/transactions/(?P<txn_id>\d{1,18})", "txn_get", needs_auth=True)(_h_txn_get)
        r("PATCH", r"/api/transactions/(?P<txn_id>\d{1,18})", "txn_update", needs_auth=True)(_h_txn_update)
        r("DELETE", r"/api/transactions/(?P<txn_id>\d{1,18})", "txn_delete", needs_auth=True)(_h_txn_delete)

        r("PUT", r"/api/settings", "settings_put", needs_auth=True)(_h_settings_put)

        r("POST", r"/api/categories", "cat_create", needs_auth=True)(_h_cat_create)
        r("PATCH", r"/api/categories/(?P<cat_id>\d{1,18})", "cat_update", needs_auth=True)(_h_cat_update)
        r("DELETE", r"/api/categories/(?P<cat_id>\d{1,18})", "cat_delete", needs_auth=True)(_h_cat_delete)

        r("POST", r"/api/demo/seed", "demo_seed", needs_auth=True)(_h_demo_seed)
        r("POST", r"/api/demo/clear", "demo_clear", needs_auth=True)(_h_demo_clear)
        r("GET", r"/api/export.csv", "export", needs_auth=True)(_h_export)


def _looks_persian(text: str) -> bool:
    return any("\u0600" <= ch <= "\u06ff" for ch in text)


# ------------------------------------------------------------------ handlers
def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _public_user(user: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": user["id"],
        "username": user["username"],
        "first_name": user["first_name"],
        "last_name": user["last_name"],
        "display_name": _display_name(user),
        "theme": user["theme"],
        "currency": user["display_currency"],
        "timezone": user["timezone"],
        "created_at": user["created_at"],
    }


def _display_name(user: dict[str, Any]) -> str:
    full = " ".join(x for x in [user.get("first_name"), user.get("last_name")] if x).strip()
    return full or (("@" + user["username"]) if user.get("username") else "کاربر تَراز")


def _h_health(app: TarazApp, req: Request) -> Response:
    db_ok = app.db.integrity_ok()
    return json_response({
        "ok": db_ok,
        "api_ok": True,
        "app": "taraz",
        "version": app.config.ui.version,
        "db": "ok" if db_ok else "error",
        "bot_configured": bool(app.config.bot_token),
        "tunnel": app.status.get("tunnel_url"),
        "tunnel_state": app.status.get("tunnel_state", "disabled"),
        "demo_mode": app.config.demo_mode,
        "time": _now_iso(),
        "uptime_seconds": int(time.time() - app.started_at),
    })


def _h_auth(app: TarazApp, req: Request) -> Response:
    from app.security.initdata import InitDataError, validate_init_data

    if not app.rate.allow(f"a:{req.client_ip}", app.config.security.auth_rate_limit_per_minute):
        return json_response(
            {"error": {"code": "rate_limited", "message": "تلاش‌های ورود زیاد است؛ کمی صبر کنید."}},
            status=429,
        )
    payload = req.json

    # Explicit local demo sign-in — only on this machine and only if demo mode is
    # enabled by the launcher/operator. Clearly not Telegram-authenticated.
    if payload.get("demo") is True:
        if not app.config.demo_mode:
            raise ApiError(403, "demo_disabled", "حالت نمایش محلی فعال نیست.")
        if not _is_loopback_ip(req.client_ip):
            raise ApiError(403, "demo_local_only", "حالت نمایش محلی فقط از همین کامپیوتر در دسترس است.")
        user = user_service.upsert_user(
            app.db, DEMO_TELEGRAM_ID, "taraz_demo", "مهمان", "آزمایشی", "fa"
        )
        token, exp = app.sessions.issue(int(user["id"]), DEMO_TELEGRAM_ID)
        return _auth_response(app, req, user, token, exp, demo=True)

    identity = None
    text = payload.get("init_data")
    if not isinstance(text, str) or len(text) > 8192:
        text = req.headers.get("x-telegram-init-data")
    if not app.config.bot_token:
        raise ApiError(503, "no_bot_token",
                       "توکن ربات روی سرور تنظیم نشده است؛ فایل راه‌اندازی را بررسی کنید.")
    try:
        identity = validate_init_data(
            text,
            app.config.bot_token,
            max_age_seconds=app.config.security.initdata_max_age_seconds,
        )
    except InitDataError as exc:
        raise ApiError(401, exc.code, exc.message_fa) from exc

    user = user_service.upsert_user(
        app.db,
        identity.user_id,
        identity.username,
        identity.first_name,
        identity.last_name,
        identity.language_code,
    )
    token, exp = app.sessions.issue(int(user["id"]), identity.user_id)
    log.info("Authenticated internal user %s via verified Telegram identity", user["id"])
    return _auth_response(app, req, user, token, exp, demo=False)


def _is_loopback_ip(ip: str) -> bool:
    return ip in ("127.0.0.1", "::1", "localhost")


def _auth_response(app: TarazApp, req: Request, user: dict[str, Any], token: str, exp: int,
                   demo: bool) -> Response:
    host = (req.headers.get("host") or "").split(":")[0]
    is_https = not (host in ("127.0.0.1", "localhost", "") )
    cookie = (
        f"{SESSION_COOKIE}={token}; Path=/; HttpOnly; SameSite=Lax; Max-Age="
        f"{max(0, exp - int(time.time()))}" + ("; Secure" if is_https else "")
    )
    return json_response(
        {
            "token": token,
            "expires_at": exp,
            "demo": demo,
            "user": _public_user(user),
            "categories": cat_service.list_categories(app.db, int(user["id"])),
            "server_time": _now_iso(),
        },
        headers={"Set-Cookie": cookie},
    )


def _h_logout(app: TarazApp, req: Request) -> Response:
    return json_response(
        {"ok": True},
        headers={
            "Set-Cookie": f"{SESSION_COOKIE}=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0"
        },
    )


def _h_me(app: TarazApp, req: Request) -> Response:
    user = app._user(req)
    today = app._today(req)
    return json_response({
        "user": _public_user(user),
        "categories": cat_service.list_categories(app.db, int(user["id"])),
        "today": jalali.format_ymd(*today),
        "today_label": f"{jalali.WEEKDAY_NAMES[jalali.weekday_index(*today)]} {money.format_number_fa(today[2])} "
                       f"{jalali.PERSIAN_MONTHS[today[1] - 1]}",
        "demo": demo_service.demo_status(app.db, int(user["id"])),
        "server_time": _now_iso(),
        "limits": {
            "amount_max_rials": MAX_AMOUNT_RIALS,
            "note_max": 300,
            "colors": ALLOWED_COLORS,
            "icons": sorted(ALLOWED_ICONS),
        },
    })


def _month_param(req: Request, default: str | None = None) -> str:
    month = req.q("month") or default
    if not month:
        raise ApiError(400, "bad_month", "ماه انتخاب نشده است.")
    if not re.fullmatch(r"\d{4}-\d{2}", month):
        raise ApiError(400, "bad_month", "ماه نامعتبر است.")
    y, m = int(month[:4]), int(month[5:7])
    if not (1178 <= y <= 1634 and 1 <= m <= 12):
        raise ApiError(400, "bad_month", "ماه نامعتبر است.")
    return month


def _include_demo(req: Request) -> bool:
    return req.q("include_demo", "1") not in ("0", "false", "no")


def _h_dashboard(app: TarazApp, req: Request) -> Response:
    user = app._user(req)
    today = app._today(req)
    month = _month_param(req, default=f"{today[0]:04d}-{today[1]:02d}")
    include_demo = _include_demo(req)
    summary = reports_service.dashboard_summary(app.db, int(user["id"]), month, include_demo)
    recent = txn_service.recent_transactions(app.db, int(user["id"]), 6, include_demo)
    demo = demo_service.demo_status(app.db, int(user["id"]))
    y, m = int(month[:4]), int(month[5:7])
    return json_response({
        "month": month,
        "month_label": f"{jalali.PERSIAN_MONTHS[m - 1]} {money.format_number_fa(y)}",
        "summary": summary,
        "recent": recent,
        "demo": demo,
        "today": jalali.format_ymd(*today),
        "today_day": today[2],
        "weekday": jalali.WEEKDAY_NAMES[jalali.weekday_index(*today)],
        "is_current_month": (today[0], today[1]) == (y, m),
    })


def _h_reports(app: TarazApp, req: Request) -> Response:
    user = app._user(req)
    today = app._today(req)
    month = _month_param(req, default=f"{today[0]:04d}-{today[1]:02d}")
    include_demo = _include_demo(req)
    report = reports_service.month_report(app.db, int(user["id"]), month, include_demo)
    y, m = int(month[:4]), int(month[5:7])
    report["month_label"] = f"{jalali.PERSIAN_MONTHS[m - 1]} {money.format_number_fa(y)}"
    report["days_in_month"] = jalali.jalali_month_length(y, m)
    report["demo"] = demo_service.demo_status(app.db, int(user["id"]))
    return json_response(report)


def _amount_from_payload(app: TarazApp, req: Request, user: dict[str, Any], data: dict[str, Any]) -> int:
    """Accept ``amount`` in the *user's display currency* or explicit ``amount_rials``."""
    if "amount_rials" in data:
        raw = data["amount_rials"]
        if isinstance(raw, float) or (isinstance(raw, str) and not raw.isdigit()):
            raise ApiError(400, "bad_amount", "مبلغ باید عدد صحیح باشد.")
        try:
            value = int(raw)
        except (TypeError, ValueError):
            raise ApiError(400, "bad_amount", "مبلغ نامعتبر است.") from None
        if value <= 0 or value > MAX_AMOUNT_RIALS:
            raise ApiError(400, "bad_amount", "مبلغ واردشده معتبر نیست.")
        return value
    currency = user["display_currency"]
    raw = data.get("amount", "")
    try:
        units = parse_positive_int(raw)
    except ValueError as exc:
        raise ApiError(400, "bad_amount", str(exc)) from exc
    if currency == "toman":
        try:
            return toman_to_rials(units)
        except ValueError as exc:
            raise ApiError(400, "bad_amount", str(exc)) from exc
    return units


def _txn_payload(app: TarazApp, req: Request, user: dict[str, Any], data: dict[str, Any],
                 today: tuple[int, int, int]) -> dict[str, Any]:
    txn_type = data.get("type", "expense")
    if txn_type not in ("expense", "income"):
        raise ApiError(400, "bad_type", "نوع تراکنش نامعتبر است.")
    category_id = data.get("category_id")
    if category_id is None:
        cat = cat_service.pick_default_category(app.db, user, txn_type)
        if not cat:
            raise ApiError(400, "no_category", "دسته‌ای برای این نوع وجود ندارد.")
        category_id = cat["id"]
    if not isinstance(category_id, int) or isinstance(category_id, bool):
        raise ApiError(400, "bad_category", "دسته نامعتبر است.")
    amount_rials = _amount_from_payload(app, req, user, data)
    tx_date = data.get("date") or jalali.format_ymd(*today)
    if jalali.parse_ymd(tx_date) is None:
        raise ApiError(400, "bad_date", "تاریخ نامعتبر است.")
    note = data.get("note")
    return {
        "category_id": category_id,
        "txn_type": txn_type,
        "amount_rials": amount_rials,
        "tx_date": tx_date,
        "note": note,
    }


def _h_txn_create(app: TarazApp, req: Request) -> Response:
    user = app._user(req)
    if not app.rate.allow(f"tw:{user['id']}", app.config.security.write_rate_limit_per_minute * 2):
        raise ApiError(429, "rate_limited", "تعداد ثبت‌ها زیاد است؛ کمی صبر کنید.")
    data = req.json
    fields = _txn_payload(app, req, user, data, app._today(req))
    row, created = txn_service.create_transaction(
        app.db,
        int(user["id"]),
        fields["category_id"],
        fields["txn_type"],
        fields["amount_rials"],
        fields["tx_date"],
        fields["note"],
        data.get("idempotency_key"),
    )
    if created:
        access_log.info("txn_create user=%s type=%s", user["id"], fields["txn_type"])
    return json_response({"transaction": row, "created": created}, status=201 if created else 200)


def _h_txn_list(app: TarazApp, req: Request) -> Response:
    user = app._user(req)
    try:
        limit = int(req.q("limit", "25"))
        offset = int(req.q("offset", "0"))
    except ValueError:
        raise ApiError(400, "bad_pagination", "صفحه‌بندی نامعتبر است.") from None
    cat_raw = req.q("category_id")
    category_id = None
    if cat_raw:
        if not cat_raw.isdigit():
            raise ApiError(400, "bad_category", "دسته نامعتبر است.")
        category_id = int(cat_raw)
    result = txn_service.list_transactions(
        app.db,
        int(user["id"]),
        month=req.q("month"),
        date_from=req.q("from"),
        date_to=req.q("to"),
        txn_type=req.q("type") if req.q("type") else None,
        category_id=category_id,
        search=req.q("q"),
        include_demo=_include_demo(req),
        limit=limit,
        offset=offset,
    )
    return json_response(result)


def _txn_id(req: Request) -> int:
    try:
        return int(req.params["txn_id"])
    except (KeyError, ValueError):
        raise ApiError(400, "bad_id", "شناسه نامعتبر است.") from None


def _h_txn_get(app: TarazApp, req: Request) -> Response:
    user = app._user(req)
    row = txn_service.get_transaction(app.db, int(user["id"]), _txn_id(req))
    if row is None:
        raise ApiError(404, "not_found", "تراکنش پیدا نشد.")
    return json_response({"transaction": row})


def _h_txn_update(app: TarazApp, req: Request) -> Response:
    user = app._user(req)
    data = req.json
    txn_type = data.get("type")
    if txn_type is not None and txn_type not in ("expense", "income"):
        raise ApiError(400, "bad_type", "نوع تراکنش نامعتبر است.")
    amount_rials = None
    if "amount" in data or "amount_rials" in data:
        amount_rials = _amount_from_payload(app, req, user, data)
    tx_date = data.get("date")
    if tx_date is not None and jalali.parse_ymd(tx_date) is None:
        raise ApiError(400, "bad_date", "تاریخ نامعتبر است.")
    category_id = data.get("category_id")
    if category_id is not None and (not isinstance(category_id, int) or isinstance(category_id, bool)):
        raise ApiError(400, "bad_category", "دسته نامعتبر است.")
    note_provided = "note" in data
    row = txn_service.update_transaction(
        app.db,
        int(user["id"]),
        _txn_id(req),
        category_id=category_id,
        txn_type=txn_type,
        amount_rials=amount_rials,
        tx_date=tx_date,
        note=data.get("note"),
        note_provided=note_provided,
    )
    return json_response({"transaction": row})


def _h_txn_delete(app: TarazApp, req: Request) -> Response:
    user = app._user(req)
    txn_service.delete_transaction(app.db, int(user["id"]), _txn_id(req))
    return json_response({"ok": True})


def _h_settings_put(app: TarazApp, req: Request) -> Response:
    user = app._user(req)
    data = req.json
    updated = user_service.update_settings(
        app.db,
        int(user["id"]),
        theme=data.get("theme"),
        display_currency=data.get("currency"),
        timezone_name=data.get("timezone"),
    )
    return json_response({
        "user": _public_user(updated),
        "categories": cat_service.list_categories(app.db, int(user["id"])),
    })


def _h_cat_create(app: TarazApp, req: Request) -> Response:
    user = app._user(req)
    data = req.json
    cat = cat_service.create_category(
        app.db, int(user["id"]), data.get("name", ""), data.get("type", ""),
        data.get("color"), data.get("icon"),
    )
    return json_response({"category": cat}, status=201)


def _h_cat_update(app: TarazApp, req: Request) -> Response:
    user = app._user(req)
    data = req.json
    cat_id = req.params.get("cat_id", "")
    if not cat_id.isdigit():
        raise ApiError(400, "bad_id", "شناسه نامعتبر است.")
    archived = data.get("archived")
    if archived is not None and not isinstance(archived, bool):
        raise ApiError(400, "bad_archived", "مقدار بایگانی نامعتبر است.")
    cat = cat_service.update_category(
        app.db, int(user["id"]), int(cat_id),
        name=data.get("name"), color=data.get("color"), icon=data.get("icon"),
        archived=archived,
    )
    return json_response({"category": cat})


def _h_cat_delete(app: TarazApp, req: Request) -> Response:
    user = app._user(req)
    cat_id = req.params.get("cat_id", "")
    if not cat_id.isdigit():
        raise ApiError(400, "bad_id", "شناسه نامعتبر است.")
    cat_service.delete_category(app.db, int(user["id"]), int(cat_id))
    return json_response({"ok": True})


def _h_demo_seed(app: TarazApp, req: Request) -> Response:
    user = app._user(req)
    today = app._today(req)
    month = _month_param(req, default=f"{today[0]:04d}-{today[1]:02d}")
    result = demo_service.seed_demo_data(app.db, user, month)
    return json_response({
        **result,
        "demo": demo_service.demo_status(app.db, int(user["id"])),
    })


def _h_demo_clear(app: TarazApp, req: Request) -> Response:
    user = app._user(req)
    data = req.json
    if data.get("confirm") is not True:
        raise ApiError(400, "confirm_required", "برای حذف داده‌های آزمایشی، تأیید لازم است.")
    removed = demo_service.clear_demo_data(app.db, int(user["id"]))
    return json_response({"removed": removed, "demo": demo_service.demo_status(app.db, int(user["id"]))})


def _h_export(app: TarazApp, req: Request) -> Response:
    user = app._user(req)
    filename, payload, count = export_service.export_transactions_csv(
        app.db, user, include_demo=_include_demo(req)
    )
    access_log.info("export user=%s rows=%s", user["id"], count)
    return Response(
        status=200,
        body=payload,
        content_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ------------------------------------------------------------------ HTTP glue
_STATIC_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".webp": "image/webp",
    ".woff2": "font/woff2",
    ".ico": "image/x-icon",
    ".webmanifest": "application/manifest+json",
}


class TarazHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, addr: tuple[str, int], app: TarazApp) -> None:
        self.taraz = app
        super().__init__(addr, TarazRequestHandler)

    def handle_error(self, request: Any, client_address: Any) -> None:  # noqa: D401
        """Silence connection resets — they are normal, not crashes.

        When the public tunnel drops (or the user closes the mini app mid
        request), Windows raises ConnectionResetError / 10054 and
        socketserver dumps a full traceback. Consoles cannot tell a traceback
        from a crash, and the user reasonably reads it as "the bot broke".
        Real programming errors still get logged, just without the stack wall.
        """
        import sys as _sys
        import traceback as _traceback
        from socket import timeout as _socket_timeout

        exc_type, exc, _tb = _sys.exc_info()
        benign = (
            ConnectionResetError,
            ConnectionAbortedError,
            BrokenPipeError,
            _socket_timeout,
            TimeoutError,
        )
        if exc_type is not None and issubclass(exc_type, benign):
            logging.getLogger("taraz.http").debug(
                "Client connection closed early (%s) — ignored", exc_type.__name__
            )
            return
        # Anything else: one compact line, full detail only in the log file.
        logging.getLogger("taraz.http").warning(
            "Unhandled error while serving %s: %s",
            client_address,
            exc_type.__name__ if exc_type else "?",
        )
        logging.getLogger("taraz.http").debug(
            "%s", "".join(_traceback.format_exception(exc_type, exc, _tb))
        )


class TarazRequestHandler(BaseHTTPRequestHandler):
    server: TarazHTTPServer
    protocol_version = "HTTP/1.1"
    server_version = "Taraz/1.0"
    sys_version = ""

    def log_message(self, fmt: str, *args: Any) -> None:  # quiet, no raw URIs
        pass

    # ------------------------------------------------------------------ verbs
    def do_GET(self) -> None:  # noqa: N802
        self._handle("GET")

    def do_HEAD(self) -> None:  # noqa: N802
        self._handle("HEAD")

    def do_POST(self) -> None:  # noqa: N802
        self._handle("POST")

    def do_PUT(self) -> None:  # noqa: N802
        self._handle("PUT")

    def do_PATCH(self) -> None:  # noqa: N802
        self._handle("PATCH")

    def do_DELETE(self) -> None:  # noqa: N802
        self._handle("DELETE")

    def do_OPTIONS(self) -> None:  # noqa: N802
        self._send_simple(204, b"", "text/plain")

    # --------------------------------------------------------------- internals
    def _handle(self, method: str) -> None:
        app = self.server.taraz
        started = time.monotonic()
        parsed = urlsplit(self.path)
        path = parsed.path
        client_ip = self.client_address[0]

        if path.startswith("/api/"):
            try:
                body = self._read_body(app.config.server.max_body_bytes)
            except ApiError as exc:
                self._send_json_error(exc)
                return
            req = Request(
                method=method,
                path=path,
                query=parse_qs(parsed.query, keep_blank_values=False, max_num_fields=30),
                headers={k.lower(): v for k, v in self.headers.items()},
                client_ip=client_ip,
                body=body,
            )
            resp = app.handle(req)
            self._send_response(resp, app)
            access_log.info("%s %s %s %.0fms", method, _route_label(path), resp.status,
                            (time.monotonic() - started) * 1000)
            return

        if method not in ("GET", "HEAD"):
            self._send_simple(405, b"", "text/plain")
            return
        self._serve_static(path, app, method)

    def _read_body(self, limit: int) -> bytes:
        length_raw = self.headers.get("content-length")
        if length_raw is None:
            return b""
        try:
            length = int(length_raw)
        except ValueError:
            raise ApiError(400, "bad_length", "طول بدنه نامعتبر است.") from None
        if length < 0:
            raise ApiError(400, "bad_length", "طول بدنه نامعتبر است.")
        if length > limit:
            raise ApiError(413, "too_large", "حجم درخواست بیش از حد مجاز است.")
        return self.rfile.read(length) if length else b""

    def _send_json_error(self, exc: ApiError) -> None:
        body = json.dumps({"error": {"code": exc.code, "message": exc.message_fa}},
                          ensure_ascii=False).encode()
        self._send_simple(exc.status, body, "application/json; charset=utf-8")

    def _send_response(self, resp: Response, app: TarazApp) -> None:
        is_https = not _is_local_host(self.headers.get("host", ""))
        headers = dict(resp.headers)
        headers.update(security_headers(app.origin_guard.frame_ancestors(
            app.config.security.extra_frame_ancestors), is_https=is_https))
        self.send_response(resp.status)
        self.send_header("Content-Type", resp.content_type)
        self.send_header("Content-Length", str(len(resp.body)))
        for k, v in headers.items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(resp.body)

    def _send_simple(self, status: int, body: bytes, content_type: str) -> None:
        app = self.server.taraz
        is_https = not _is_local_host(self.headers.get("host", ""))
        headers = security_headers(app.origin_guard.frame_ancestors(
            app.config.security.extra_frame_ancestors), is_https=is_https)
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for k, v in headers.items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    # ---------------------------------------------------------------- static
    def _serve_static(self, path: str, app: TarazApp, method: str) -> None:
        frontend = app.config.frontend_dir.resolve()
        if path in ("/", "/index.html"):
            file_path = frontend / "index.html"
        elif path.startswith("/static/"):
            rel = path[len("/static/"):]
            candidate = (frontend / rel).resolve()
            try:
                candidate.relative_to(frontend)
            except ValueError:
                self._send_simple(404, b"not found", "text/plain")
                return
            file_path = candidate
        else:
            self._send_simple(404, b"not found", "text/plain")
            return

        if not file_path.is_file():
            self._send_simple(404, b"not found", "text/plain")
            return
        try:
            size = file_path.stat().st_size
        except OSError:
            self._send_simple(404, b"not found", "text/plain")
            return
        if size > app.config.server.static_max_bytes:
            self._send_simple(413, b"too large", "text/plain")
            return
        ext = file_path.suffix.lower()
        ctype = _STATIC_TYPES.get(ext) or mimetypes.guess_type(str(file_path))[0] or "application/octet-stream"
        try:
            payload = file_path.read_bytes()
        except OSError:
            self._send_simple(500, b"read error", "text/plain")
            return
        is_https = not _is_local_host(self.headers.get("host", ""))
        headers = security_headers(app.origin_guard.frame_ancestors(
            app.config.security.extra_frame_ancestors), is_https=is_https)
        if ext in (".css", ".js", ".woff2", ".png", ".svg", ".webp", ".ico"):
            headers["Cache-Control"] = "public, max-age=3600"
        if ext == ".html":
            headers["Cache-Control"] = "no-store"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(payload)))
        for k, v in headers.items():
            self.send_header(k, v)
        self.end_headers()
        if method != "HEAD":
            self.wfile.write(payload)


def _is_local_host(host_header: str) -> bool:
    host = host_header.split(":")[0] if host_header else ""
    return host in ("127.0.0.1", "localhost", "::1", "")


def _route_label(path: str) -> str:
    if re.match(r"^/api/transactions/\d+$", path):
        return "/api/transactions/:id"
    if re.match(r"^/api/categories/\d+$", path):
        return "/api/categories/:id"
    return path


def create_server(app: TarazApp) -> TarazHTTPServer:
    return TarazHTTPServer((app.config.server.host, app.config.server.port), app)
