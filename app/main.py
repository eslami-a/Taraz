"""Taraz entrypoint — starts the HTTP app, the tunnel and the Telegram bot.

Usage
-----
    python -m app.main                 # full Telegram mode (asks for the token)
    python -m app.main --web-only      # local browser only (no tunnel, no bot)
    python -m app.main --demo          # + local demo sign-in (loopback only)
    python -m app.main --no-tunnel     # keep polling? no — see below
    python -m app.main --no-bot        # HTTP + tunnel only (advanced)

Environment overrides: TARAZ_BOT_TOKEN, TARAZ_PORT, TARAZ_DEMO, TARAZ_DB_PATH,
TARAZ_PROXY_ENABLED, TARAZ_TUNNEL_ENABLED.
"""

from __future__ import annotations

import sys

# Hard floor: the code below uses `X | Y` unions and other 3.9+ syntax. Say it
# plainly instead of dying with a SyntaxError/ImportError traceback that looks
# like "the bot does not start".
if sys.version_info < (3, 9):  # pragma: no cover - depends on the interpreter
    print()
    print("  TARAZ needs Python 3.9 or newer.")
    print("  Installed: %d.%d.%d" % sys.version_info[:3])
    print("  Install from https://www.python.org/downloads/ and tick")
    print('  "Add python.exe to PATH", then run START.bat again.')
    print("  (START.bat can also download a portable Python automatically.)")
    print()
    raise SystemExit(2)

import argparse
import getpass
import logging
import logging.handlers
import os
import signal
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path

# Allow `python app/main.py` as well as `python -m app.main`.
if __package__ in (None, ""):  # pragma: no cover - script mode
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    __package__ = "app"

from app.config import Config, ConfigError, load_config, validate_bot_token
from app.db.db import Database
from app.security.session import SessionManager, load_or_create_secret
from app.server.http_app import TarazApp, create_server
from app.services.backup import create_backup, restore_instructions
from app.tunnel.runner import TunnelError, TunnelRunner

log = logging.getLogger("taraz")


# --------------------------------------------------------------------- logging
def _harden_console() -> None:
    """Windows consoles use legacy code pages; never crash on an odd character."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")  # type: ignore[attr-defined]
        except (AttributeError, ValueError, OSError):
            pass


def setup_logging(log_dir: Path, verbose: bool = False) -> None:
    _harden_console()
    log_dir.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger()
    root.setLevel(logging.DEBUG if verbose else logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s", "%H:%M:%S")

    console = logging.StreamHandler(sys.stdout)
    console.setLevel(logging.INFO)
    console.setFormatter(fmt)

    file_handler = logging.handlers.RotatingFileHandler(
        log_dir / "taraz.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8"
    )
    file_handler.setLevel(logging.INFO)
    file_handler.setFormatter(fmt)

    access_file = logging.handlers.RotatingFileHandler(
        log_dir / "access.log", maxBytes=1_000_000, backupCount=2, encoding="utf-8"
    )
    access_file.setLevel(logging.INFO)
    access_file.setFormatter(fmt)

    root.handlers.clear()
    root.addHandler(console)
    root.addHandler(file_handler)
    logging.getLogger("taraz.access").propagate = False
    logging.getLogger("taraz.access").addHandler(access_file)
    logging.getLogger("taraz.access").addHandler(console)
    logging.getLogger("taraz.access").setLevel(logging.INFO)


# ------------------------------------------------------------------- helpers
BANNER = (
    "\n"
    "  ==============================================\n"
    "   TARAZ  -  Persian expense tracker (mini app)\n"
    "  ==============================================\n"
)


def _banner() -> str:
    # Console output is deliberately English/ASCII: Windows consoles use a legacy
    # code page where Persian renders as garbled characters. All Persian text lives
    # inside the app itself.
    return BANNER


def _ask_token() -> str | None:
    if not sys.stdin or not sys.stdin.isatty():
        return None
    attempts = 0
    while attempts < 3:
        attempts += 1
        print()
        print("  Paste your Telegram bot token and press Enter.")
        print("  (It is not shown while typing. Press Enter alone to skip and run")
        print("   the local preview without Telegram.)")
        print("  Tip: run START.bat --save-token once to stop retyping it.")
        try:
            token = getpass.getpass("  Bot token: ").strip()
        except (EOFError, KeyboardInterrupt):
            return None
        if not token:
            return None
        if validate_bot_token(token):
            return token
        print("  ! That does not look like a bot token (expected like 123456789:AA...).")
    return None


def _check_proxy(config: Config) -> bool:
    import socket

    if not config.proxy.enabled:
        return True
    try:
        with socket.create_connection((config.proxy.host, config.proxy.port), timeout=3):
            return True
    except OSError:
        return False


def _persist_token_if_configured(token: str) -> None:
    """Optionally store the token in config/secret.toml (explicitly git-ignored)."""
    path = Path(__file__).resolve().parents[1] / "config" / "secret.toml"
    try:
        existing = path.read_text(encoding="utf-8") if path.exists() else ""
        if token in existing:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(
                "# فقط محلی — این فایل هرگز نباید توزیع یا آپلود شود.\n"
                f'bot_token = "{token}"\n'
            )
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
    except OSError:
        pass


# ---------------------------------------------------------------------- main
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Taraz — Persian Telegram Mini App")
    parser.add_argument("--web-only", action="store_true",
                        help="local server only; no tunnel, no bot")
    parser.add_argument("--demo", action="store_true",
                        help="enable local preview sign-in (this computer only)")
    parser.add_argument("--port", type=int, default=None, help="local server port")
    parser.add_argument("--no-tunnel", action="store_true", help="skip the public tunnel")
    parser.add_argument("--no-bot", action="store_true", help="skip the Telegram bot")
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument("--save-token", action="store_true",
                        help="remember the pasted token in config/secret.toml (local only)")
    args = parser.parse_args(argv)

    try:
        config = load_config()
    except ConfigError as exc:
        print(f"\nCONFIG ERROR: {exc}")
        return 2
    if args.port:
        config = replace(config, server=replace(config.server, port=args.port))
    if args.demo:
        config = replace(config, demo_mode=True)
    if args.web_only:
        config = replace(config, tunnel=replace(config.tunnel, enabled=False))

    setup_logging(config.log_dir, verbose=args.verbose)
    print(_banner(), flush=True)

    # --- token acquisition -------------------------------------------------
    token = config.bot_token
    if not args.web_only and not args.no_bot:
        if not token:
            print("  A Telegram bot token is required to connect the bot.")
            token = _ask_token()
            if token and args.save_token:
                _persist_token_if_configured(token)
                print("  Token saved to config/secret.toml (local file, never shared).")
        if token and not validate_bot_token(token):
            print("  ! Configured bot token format is invalid; continuing without the bot.")
            token = None
        if not token:
            print("  No token: local preview only (browser), no Telegram, no public tunnel.")
            config = replace(config, tunnel=replace(config.tunnel, enabled=False),
                             demo_mode=True, bot_token=None)
        elif config.bot_token != token:
            # BUGFIX: a token typed at the prompt must reach the app config -
            # otherwise /api/auth rejects every login with "no_bot_token" even
            # though the bot itself connected fine.
            config = replace(config, bot_token=token)
    elif args.web_only:
        # BUGFIX: `token` was captured before this branch, so --web-only still
        # started the bot when config/secret.toml contained a token.
        token = None
        config = replace(config, bot_token=None)

    # --- persistence -------------------------------------------------------
    try:
        db = Database(config.db_path)
        db.ensure_ready(config.migrations_dir)
    except Exception as exc:  # noqa: BLE001 - must be shown in Persian
        print("\nERROR: could not create or prepare the database.")
        print(f"  Path: {config.db_path}")
        print(f"  Details: {type(exc).__name__}: {exc}")
        print("  Fix: the project folder must be writable (not inside Program Files).")
        return 3
    log.info("Database ready at %s", config.db_path)

    secret = load_or_create_secret(config.root / "runtime" / "session.key")
    sessions = SessionManager(secret, ttl_seconds=config.security.session_ttl_hours * 3600)
    status: dict[str, object] = {"tunnel_url": None, "tunnel_state": "disabled"}
    app = TarazApp(config, db, sessions, status)

    # --- HTTP server -------------------------------------------------------
    server = create_server(app)
    port = server.server_address[1]
    app.origin_guard.set_local("127.0.0.1", port)
    thread = threading.Thread(target=server.serve_forever, name="taraz-http", daemon=True)
    thread.start()
    print(f"[OK] Local server:   http://127.0.0.1:{port}", flush=True)

    # --- tunnel ------------------------------------------------------------
    bot_holder: dict[str, object] = {}
    stop_event = threading.Event()

    def _on_down() -> None:
        """The old URL is dead: never let the bot or /api/health report it."""
        status["tunnel_url"] = None
        status["tunnel_state"] = "down"
        app.origin_guard.set_tunnel(None, config.tunnel.origin_suffixes)
        print("[!] Public tunnel is DOWN - reconnecting; the bot button is being "
              "updated so it cannot open a dead page.", flush=True)
        # Clear the Telegram menu button *now* instead of waiting for the next
        # getUpdates round-trip (up to 20 s) to notice the change. Without this,
        # a tap during the gap lands on the provider's "No tunnel here" page.
        bot = bot_holder.get("bot")
        if bot is not None:
            try:
                bot.refresh_menu_button()  # type: ignore[attr-defined]
            except Exception as exc:  # noqa: BLE001
                log.warning("Menu button reset failed: %s", type(exc).__name__)

    def _on_url(url: str) -> None:
        status["tunnel_url"] = url
        status["tunnel_state"] = "up"
        app.origin_guard.set_tunnel(url, config.tunnel.origin_suffixes)
        print(f"[OK] Public tunnel:  {url}", flush=True)
        bot = bot_holder.get("bot")
        if bot is not None:
            try:
                bot.refresh_menu_button()  # type: ignore[attr-defined]
            except Exception as exc:  # noqa: BLE001
                log.warning("Menu button refresh failed: %s", type(exc).__name__)

    tunnel: TunnelRunner | None = None
    if config.tunnel.enabled and token:
        if config.proxy.enabled and not _check_proxy(config):
            print(f"[!] Proxy 127.0.0.1:{config.proxy.port} is not responding. Start v2rayN.",
                  flush=True)
        tunnel = TunnelRunner(config, port, on_url=_on_url, on_down=_on_down)
        tunnel.start()
        deadline = time.time() + config.tunnel.startup_timeout_seconds + 15
        while time.time() < deadline and not status["tunnel_url"] and tunnel.state != "down":
            time.sleep(0.3)

    # --- bot ---------------------------------------------------------------
    if token and not args.no_bot:
        from app.bot.telegram_bot import TelegramBot

        proxy_url = config.proxy.url if config.proxy.enabled else None
        bot = TelegramBot(token, proxy_url, lambda: status.get("tunnel_url"), stop_event)
        try:
            bot.start()
            bot_holder["bot"] = bot
            print(f"[OK] Bot connected:  @{bot.username}", flush=True)
        except Exception as exc:  # noqa: BLE001
            log.error("Bot could not start: %s", type(exc).__name__)
            print("[!] Bot did not start. Check your internet / proxy connection.", flush=True)

    # --- diagnostics + summary --------------------------------------------
    try:
        create_backup(db, config.backup_dir)
    except Exception as exc:  # noqa: BLE001
        log.warning("Startup backup failed: %s", type(exc).__name__)

    print()
    print("=" * 62)
    if token and status["tunnel_url"]:
        print("  Open your bot in Telegram and send /start.")
        print("  The mini app opens from the message button or the chat menu button.")
    elif token:
        print("  [!] Public tunnel is DOWN - the Telegram mini app cannot open.")
        print("  Local preview: http://127.0.0.1:" + str(port))
    else:
        print("  Local-only mode (open in the browser on this computer):")
        print("  http://127.0.0.1:" + str(port))
        print("  Data stays in database/taraz.db on this computer.")
    print("  Keep this window OPEN - closing it stops the server, tunnel and bot.")
    print("  Auto backups: " + config.backup_dir.as_posix())
    print("=" * 62)
    print()

    if args.no_bot or not token or args.web_only:
        print("Running. Press Ctrl+C to stop.")
    print()

    stop_evt = threading.Event()

    def _shutdown(signum=None, frame=None):  # noqa: ANN001, ARG001
        stop_evt.set()

    try:
        signal.signal(signal.SIGINT, _shutdown)
        signal.signal(signal.SIGTERM, _shutdown)
    except (ValueError, OSError):
        pass

    try:
        while not stop_evt.is_set():
            time.sleep(0.4)
            if sys.stdin and sys.stdin.isatty():
                pass
    except KeyboardInterrupt:
        pass
    finally:
        print("\nShutting down ...", flush=True)
        stop_event.set()
        if tunnel:
            tunnel.stop()
        bot = bot_holder.get("bot")
        if bot is not None:
            try:
                bot.stop()  # type: ignore[attr-defined]
            except Exception:  # noqa: BLE001
                pass
        try:
            create_backup(db, config.backup_dir)
            log.info("Shutdown backup created. " + restore_instructions(config.db_path))
        except Exception as exc:  # noqa: BLE001
            log.warning("Shutdown backup failed: %s", type(exc).__name__)
        server.shutdown()
        server.server_close()
        print("Bye.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
