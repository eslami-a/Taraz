"""Shared pytest fixtures: isolated test database + real HTTP server + helpers.

Every test gets a fresh temporary SQLite database. The server binds to
127.0.0.1 on an OS-assigned port. No real user data is ever touched.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import shutil
import socket
import sys
import threading
import time
from pathlib import Path
from urllib.parse import urlencode

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import Config, ProxyConfig, SecurityConfig, ServerConfig, TunnelConfig, UIConfig  # noqa: E402
from app.db.db import Database  # noqa: E402
from app.security.session import SessionManager  # noqa: E402
from app.server.http_app import TarazApp, create_server  # noqa: E402

TEST_BOT_TOKEN = "123456789:AAHtestTokenOnlyForAutomatedTests_000000"
ORIGIN = "http://team.telegram.test"  # treated as an allowed Telegram-ish origin? no: use 127.0.0.1


def sign_init_data(bot_token: str, fields: dict[str, str]) -> str:
    """Build correctly signed Telegram initData (official algorithm)."""
    data_check = "\n".join(f"{k}={fields[k]}" for k in sorted(fields))
    secret = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    digest = hmac.new(secret, data_check.encode(), hashlib.sha256).hexdigest()
    pairs = [(k, fields[k]) for k in sorted(fields)] + [("hash", digest)]
    return urlencode(pairs)


def make_user(uid: int, first_name: str = "کاربر", username: str | None = None) -> str:
    user = {"id": uid, "first_name": first_name, "language_code": "fa"}
    if username:
        user["username"] = username
    fields = {
        "auth_date": str(int(time.time())),
        "query_id": f"AA{uid}",
        "user": json.dumps(user, separators=(",", ":"), ensure_ascii=False),
    }
    return sign_init_data(TEST_BOT_TOKEN, fields)


class TestClient:
    """Minimal HTTP client bound to the live test server."""

    def __init__(self, base: str) -> None:
        self.base = base
        self.token: str | None = None
        self.origin = base

    def request(self, method: str, path: str, body=None, headers=None, token=None, origin=True,
                raw_init_data=None, timeout=10):
        import urllib.error
        import urllib.request

        url = self.base + path
        merged = {"X-Taraz-Client": "web"}
        tok = token if token is not None else self.token
        if tok:
            merged["Authorization"] = f"Bearer {tok}"
        if origin:
            merged["Origin"] = self.origin
        data = None
        if raw_init_data is not None:
            data = json.dumps({"init_data": raw_init_data}).encode()
            merged["Content-Type"] = "application/json"
        elif body is not None:
            data = json.dumps(body).encode()
            merged["Content-Type"] = "application/json"
        if headers:
            merged.update(headers)
        req = urllib.request.Request(url, data=data, headers=merged, method=method)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(req, timeout=timeout) as resp:
                payload = resp.read()
                ctype = resp.headers.get("content-type", "")
                return resp.status, (json.loads(payload) if "json" in ctype else payload), dict(resp.headers)
        except urllib.error.HTTPError as exc:
            payload = exc.read()
            ctype = exc.headers.get("content-type", "")
            parsed = json.loads(payload) if "json" in ctype else payload
            return exc.code, parsed, dict(exc.headers)

    def login(self, init_data: str | None = None, uid: int | None = None):
        if init_data is None:
            assert uid is not None
            init_data = make_user(uid)
        status, body, headers = self.request("POST", "/api/auth", raw_init_data=init_data)
        assert status == 200, body
        self.token = body["token"]
        return body


@pytest.fixture(scope="session")
def _frontend_ok():
    assert (ROOT / "frontend" / "index.html").exists()


@pytest.fixture()
def server(tmp_path, _frontend_ok):
    db_path = tmp_path / "test.db"
    config = Config(
        root=ROOT,
        server=ServerConfig(host="127.0.0.1", port=0),
        proxy=ProxyConfig(enabled=False),
        tunnel=TunnelConfig(enabled=False),
        security=SecurityConfig(session_ttl_hours=24, initdata_max_age_seconds=86400),
        ui=UIConfig(),
        db_path=db_path,
        log_dir=tmp_path / "logs",
        backup_dir=tmp_path / "backups",
        demo_mode=True,
        bot_token=TEST_BOT_TOKEN,
    )
    db = Database(db_path)
    db.ensure_ready(ROOT / "database" / "migrations")
    sessions = SessionManager(b"test-secret-" + b"x" * 40, ttl_seconds=3600)
    status = {"tunnel_url": None, "tunnel_state": "disabled"}
    application = TarazApp(config, db, sessions, status)
    httpd = create_server(application)
    port = httpd.server_address[1]
    application.origin_guard.set_local("127.0.0.1", port)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    client = TestClient(base)
    yield {
        "client": client,
        "db": db,
        "app": application,
        "config": config,
        "tmp": tmp_path,
        "port": port,
        "httpd": httpd,
        "stop": lambda: (httpd.shutdown(), httpd.server_close()),
    }
    httpd.shutdown()
    httpd.server_close()


@pytest.fixture()
def c(server) -> TestClient:
    return server["client"]


@pytest.fixture()
def user_a(c) -> dict:
    return c.login(uid=111111)


@pytest.fixture()
def user_b(c) -> dict:
    client_b = TestClient(c.base)
    result = client_b.login(uid=222222)
    return {"body": result, "client": client_b}


def post(c: TestClient, path: str, body=None, **kw):
    return c.request("POST", path, body=body if body is not None else {}, **kw)


def get(c: TestClient, path: str, **kw):
    return c.request("GET", path, **kw)
