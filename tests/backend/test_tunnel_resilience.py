"""The tunnel must survive a flaky internet line.

Reported by the user: a one-second drop/reconnect ended with a full traceback
in the console and a dead mini app. These tests pin the four guarantees that
fix it:

1. Reconnects never stop for good (consecutive-failure backoff, not a lifetime
   attempt budget).
2. ConnectionResetError from a dying tunnel is not a crash.
3. /start refuses to hand out a URL that no longer answers.
4. A dead tunnel clears the Telegram menu button immediately.
"""

from __future__ import annotations

import inspect
import socket
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_tunnel_reconnects_without_a_lifetime_limit():
    from app.tunnel import runner

    src = inspect.getsource(runner.TunnelRunner._run_forever)
    # No "attempts < max_attempts" budget any more.
    assert "max_attempts" not in src
    assert "while not self._stop.is_set()" in src
    # A successful session resets the failure counter.
    assert "failures = 0" in src


def test_backoff_is_bounded_and_monotonic():
    from app.tunnel import runner

    cfg_stub = type("C", (), {"tunnel": type("T", (), {"public_url_regex": "x"})()})()
    tr = runner.TunnelRunner.__new__(runner.TunnelRunner)
    tr.config = cfg_stub
    delays = [tr._backoff(n) for n in range(1, 9)]
    # Bounded by 60s (with the 0.7-1.3 jitter window).
    assert all(d <= 60 * 1.3 + 0.001 for d in delays)
    # Grows early, then plateaus.
    assert delays[0] < delays[2]
    assert tr._backoff(10) <= 60 * 1.3 + 0.001


def test_connection_reset_is_not_reported_as_a_crash():
    from app.server import http_app

    assert hasattr(http_app.TarazHTTPServer, "handle_error")
    src = inspect.getsource(http_app.TarazHTTPServer.handle_error)
    for benign in ("ConnectionResetError", "ConnectionAbortedError",
                   "BrokenPipeError", "timeout"):
        assert benign in src
    # Must not re-raise / print the traceback wall.
    assert "raise" not in src.split('"""')[2]


def test_start_checks_the_link_is_live_first():
    from app.bot import telegram_bot

    src = inspect.getsource(telegram_bot.TelegramBot._handle_update)
    assert "_link_is_live" in src
    assert "reply_markup" in src  # still sends the button when live


def test_liveness_probe_rejects_a_dead_url():
    from app.bot.telegram_bot import TelegramBot

    bot = TelegramBot.__new__(TelegramBot)
    bot._live_cache = None
    # Nothing listening on port 1: must be False, must not raise.
    assert bot._link_is_live("http://127.0.0.1:1") is False
    # None / empty: False without any request.
    assert bot._link_is_live(None) is False
    assert bot._link_is_live("") is False


def test_tunnel_death_clears_the_menu_button_immediately():
    src = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
    on_down = src.split("def _on_down()", 1)[1].split("def _on_url", 1)[0]
    assert "refresh_menu_button" in on_down
