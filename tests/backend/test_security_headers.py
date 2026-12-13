"""Deployment & web-security checks (criteria 10, 11)."""

from __future__ import annotations

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def test_csp_and_framing_headers(server):
    import urllib.request

    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(server["client"].base + "/") as resp:
        headers = {k.lower(): v for k, v in resp.headers.items()}
    csp = headers["content-security-policy"]
    assert "frame-ancestors" in csp
    assert "https://web.telegram.org" in csp
    assert "default-src 'self'" in csp
    assert "script-src 'self' https://telegram.org" in csp
    assert "object-src 'none'" in csp
    # A restrictive X-Frame-Options (Pinggy-style) must never be emitted.
    assert "x-frame-options" not in headers, "X-Frame-Options would break Telegram Web"
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["referrer-policy"] == "no-referrer"
    assert headers["cache-control"] == "no-store"


def test_tunnel_origin_gets_framing(server):
    app = server["app"]
    app.origin_guard.set_tunnel("https://example-abc.lhr.life", ("lhr.life",))
    assert app.origin_guard.allowed_origin("https://example-abc.lhr.life")
    assert app.origin_guard.allowed_origin("https://web.telegram.org")
    assert not app.origin_guard.allowed_origin("https://evil.example")
    assert not app.origin_guard.allowed_origin("null")
    ancestors = app.origin_guard.frame_ancestors()
    assert "https://example-abc.lhr.life" in ancestors


def test_server_binds_loopback_only(server):
    """The HTTP server must listen on 127.0.0.1 only; the tunnel is the sole
    way in. (0.0.0.0 would expose the DB API on the LAN.)"""
    host = server["httpd"].server_address[0]
    assert host == "127.0.0.1", f"server bound to {host!r}, expected loopback"
    assert server["config"].server.host == "127.0.0.1"


def test_path_traversal_blocked(server):
    import urllib.error
    import urllib.request

    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for path in ["/static/../app/main.py", "/static/%2e%2e/app/main.py",
                 "/static/..%2f..%2fetc%2fpasswd", "/nonexistent"]:
        with pytest.raises(urllib.error.HTTPError) as exc:
            opener.open(server["client"].base + path)
        assert exc.value.code == 404


def test_large_body_rejected(server):
    import urllib.error
    import urllib.request

    token = server["client"].token or server["client"].login(uid=333).get("token")
    body = b'{"amount":"1","note":"' + b"x" * (300 * 1024) + b'"}'
    req = urllib.request.Request(
        server["client"].base + "/api/transactions",
        data=body,
        headers={"Content-Type": "application/json", "X-Taraz-Client": "web",
                 "Authorization": f"Bearer {token}", "Origin": server["client"].base},
        method="POST",
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with pytest.raises(urllib.error.HTTPError) as exc:
        opener.open(req)
    assert exc.value.code == 413


def test_static_serving_allowlist(server):
    import urllib.error
    import urllib.request

    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    base = server["client"].base
    for ok in ["/static/styles/base.css", "/static/scripts/app.js",
               "/static/assets/fonts/Vazirmatn-Regular.woff2"]:
        with opener.open(base + ok) as resp:
            assert resp.status == 200
    for blocked in ["/app/main.py", "/database/taraz.db", "/config/taraz.toml",
                    "/runtime/session.key"]:
        with pytest.raises(urllib.error.HTTPError):
            opener.open(base + blocked)


def test_no_external_resources_in_frontend():
    """No third-party CDNs/fonts/trackers; only telegram.org bridge is allowed."""
    offenders = []
    # telegram.org = WebApp bridge; www.w3.org = SVG namespace URI (never fetched).
    allowed = ("telegram.org", "t.me", "core.telegram.org", "www.w3.org/")
    for path in list((ROOT / "frontend").rglob("*.html")) + list((ROOT / "frontend").rglob("*.js")) + \
            list((ROOT / "frontend").rglob("*.css")):
        text = path.read_text(encoding="utf-8")
        for token in ["http://", "https://"]:
            idx = 0
            while True:
                idx = text.find(token, idx)
                if idx == -1:
                    break
                snippet = text[idx: idx + 120].split(" ")[0].split('"')[0].split("'")[0]
                if not any(a in snippet for a in allowed):
                    # localhost / 127.0.0.1 examples in comments are fine
                    if "127.0.0.1" not in snippet and "localhost" not in snippet:
                        offenders.append((path.name, snippet))
                idx += len(token)
    assert not offenders, offenders


def test_no_token_or_initdata_logging():
    import re

    # No logging/printing call may receive a raw initData value.
    for path in (ROOT / "app").rglob("*.py"):
        for line in path.read_text(encoding="utf-8").splitlines():
            if re.search(r"\b(log\w*|logger|print)\s*[.(]", line) and re.search(
                    r"\binit_?data\b", line, re.IGNORECASE):
                raise AssertionError(f"raw initData appears in a log call: {path}: {line.strip()}")
    src = "\n".join(p.read_text(encoding="utf-8")
                    for p in (ROOT / "app").rglob("*.py"))
    assert "mask" in src.lower()
    # Token masking helper exists on bot errors
    assert "_mask" in src
    # No client-side console logging of auth payloads
    js = "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / "frontend" / "scripts").rglob("*.js"))
    assert "console.log(initData" not in js
    assert "console.log(token" not in js


def test_session_cookie_flags(server):
    from tests.conftest import TestClient

    client = TestClient(server["client"].base)
    status, body, headers = client.request("POST", "/api/auth",
                                           raw_init_data=__import__("tests.conftest",
                                                                    fromlist=["make_user"]).make_user(555))
    assert status == 200
    cookie = headers.get("Set-Cookie", headers.get("set-cookie", ""))
    assert "HttpOnly" in cookie and "SameSite=Lax" in cookie and "Path=/" in cookie


def test_database_requires_no_network_mounts_documentation():
    readme = (ROOT / "database" / "README.md").read_text(encoding="utf-8")
    assert "WAL" in readme
    assert "backup" in readme.lower() or "پشتیبان" in readme


def test_no_secrets_shipped():
    # Runtime artefacts may exist on a machine that has run the app; what must
    # never ship is a *committed* secret or DB. Enforce via .gitignore + packager.
    assert not (ROOT / "config" / "secret.toml").exists()
    # tools/ may exist locally (generated SSH key for the tunnel); it must never be
    # packaged, and it must be git-ignored.
    ignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
    for pattern in ("runtime/", "database/*.db", "config/secret.toml", "tools/"):
        assert pattern in ignore, f".gitignore must exclude {pattern}"
    packer = (ROOT / "scripts" / "package.py").read_text(encoding="utf-8")
    for fragment in ("session.key", "taraz.db", "__pycache__", ".venv"):
        assert fragment in packer, f"packager must exclude {fragment}"
    # database/backups is covered by the DATABASE_ALLOW allow-list
    for fragment in ("DATABASE_ALLOW", "backups"):
        assert fragment in packer, f"packager must handle {fragment}"
    # Example config must not contain a real token shape
    example = (ROOT / "config" / "taraz.example.toml")
    assert example.exists()
    import re
    assert not re.search(r"\d{8,}:[A-Za-z0-9_-]{30,}", example.read_text(encoding="utf-8"))


def test_tunnel_bridge_direct_mode_without_proxy(monkeypatch):
    """proxy.enabled=false must bypass the proxy entirely in the tunnel bridge."""
    import socket
    import threading

    from app.tunnel import runner as tunnel_runner

    cfg = type("Cfg", (), {})()
    cfg.proxy = type("P", (), {"enabled": False, "host": "127.0.0.1", "port": 1})()
    cfg.tunnel = type("T", (), {
        "service_host": "127.0.0.1", "service_port": 0, "origin_suffixes": ("lhr.life",),
    })()

    # Fake "tunnel service" echoing anything it receives.
    echo = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    echo.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    echo.bind(("127.0.0.1", 0))
    echo.listen(1)
    cfg.tunnel.service_port = echo.getsockname()[1]

    saw = {}

    def serve():
        conn, _ = echo.accept()
        saw["data"] = conn.recv(1024)
        conn.sendall(b"pong")
        conn.close()

    threading.Thread(target=serve, daemon=True).start()

    bridge = tunnel_runner._BridgeServer(("127.0.0.1", 0), tunnel_runner._ProxyBridge)
    bridge.taraz_config = cfg
    threading.Thread(target=bridge.serve_forever, daemon=True).start()
    try:
        client = socket.create_connection(("127.0.0.1", bridge.server_address[1]), timeout=5)
        client.sendall(b"ping")
        reply = client.recv(16)
        client.close()
        assert reply == b"pong"
        assert saw["data"] == b"ping"
    finally:
        bridge.shutdown()
        bridge.server_close()
        echo.close()


def test_app_icons_and_manifest_are_bundled():
    """The project logo must ship as real icons - no external URLs, no 404s."""
    import json

    icons = ROOT / "frontend" / "assets" / "icons"
    for size in (192, 512):
        p = icons / f"icon-{size}.png"
        assert p.exists(), f"missing {p.name}"
        assert p.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n", f"{p.name} is not a PNG"
    assert (icons / "maskable-512.png").exists()
    assert (ROOT / "frontend" / "assets" / "favicon.svg").exists()
    assert (ROOT / "frontend" / "assets" / "favicon-48.png").exists()

    manifest = json.loads((ROOT / "frontend" / "manifest.webmanifest").read_text(encoding="utf-8"))
    assert manifest["lang"] == "fa" and manifest["dir"] == "rtl"
    assert manifest["display"] == "standalone"
    srcs = [i["src"] for i in manifest["icons"]]
    assert all(s.startswith("/static/") for s in srcs), "icons must be local"
    for src in srcs:
        rel = src.removeprefix("/static/")
        assert (ROOT / "frontend" / rel).exists(), f"manifest points at missing {src}"

    html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    for needle in ("apple-touch-icon", "manifest.webmanifest", "brand-logo"):
        assert needle in html, f"index.html lost {needle}"
    assert "#logo" not in html, "old placeholder logo symbol is still referenced"
