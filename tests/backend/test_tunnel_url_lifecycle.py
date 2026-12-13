"""Regression tests for the "No tunnel here" page.

Symptom reported from a real Windows run: Telegram opened
``https://<old>.lhr.life`` and localhost.run answered
*"There is no localhost.run tunnel at this address."*

Root cause: the tunnel runner kept the last public URL after the SSH connection
died, so ``status["tunnel_url"]`` stayed ``"up"`` and the bot kept handing out a
dead link (same for the chat menu button). A stale button from a previous run has
the same effect; the bot must clear the menu button when no URL is live.
"""

from __future__ import annotations

import subprocess
import threading
import time

from app.config import Config, ProxyConfig, ServerConfig, TunnelConfig
from app.tunnel.runner import TunnelRunner


class FakeProc:
    """Stands in for ssh: stays alive until killed, never prints a URL."""

    def __init__(self):
        self._dead = threading.Event()
        self.stdout = iter(())  # no output lines

    def wait(self, timeout=None):  # noqa: ANN001
        if self._dead.wait(timeout):
            return 1
        raise subprocess.TimeoutExpired("ssh", timeout)

    def poll(self):
        return 1 if self._dead.is_set() else None

    def kill(self):
        self._dead.set()

    def terminate(self):
        self._dead.set()


def _config() -> Config:
    return Config(
        server=ServerConfig(host="127.0.0.1", port=0),
        proxy=ProxyConfig(enabled=False),
        tunnel=TunnelConfig(enabled=True, reconnect_attempts=1,
                            startup_timeout_seconds=1),
    )


def test_url_is_cleared_when_the_connection_dies(monkeypatch):
    events: list[tuple[str, str | None]] = []

    runner = TunnelRunner(_config(), 1234,
                          on_url=lambda u: events.append(("up", u)),
                          on_down=lambda: events.append(("down", None)))
    proc = FakeProc()

    def fake_open_once():
        runner._proc = proc
        # First connection: report the URL exactly like the real runner does.
        runner.url = "https://dead-old.lhr.life"
        events.append(("up", runner.url))
        return "https://dead-old.lhr.life"

    monkeypatch.setattr(runner, "_open_once", fake_open_once)
    monkeypatch.setattr(runner, "_wait_until_dead", lambda: proc.wait())
    monkeypatch.setattr(runner, "_terminate_proc", lambda: None)

    thread = threading.Thread(target=runner._run_forever, daemon=True)
    thread.start()
    time.sleep(0.2)
    assert runner.url == "https://dead-old.lhr.life"

    # The SSH process dies -> the public URL no longer exists anywhere.
    proc.kill()
    thread.join(timeout=5)

    assert runner.url is None, "dead tunnel URL must never be cached"
    assert runner.state in ("down", "reconnecting")
    assert ("down", None) in events, "on_down must fire so main() clears status"


def test_menu_button_is_cleared_when_no_url_is_live():
    """No live URL -> setChatMenuButton(type=default), never a dead web_app link."""
    from app.bot.telegram_bot import TelegramBot

    calls: list[tuple[str, dict]] = []
    state = {"url": "https://old.lhr.life"}

    bot = TelegramBot("123456789:AAEtesttokenxxxxxxxxxxxxxxxxxxxxx",
                      proxy_url=None,
                      url_provider=lambda: state["url"],
                      stop_event=threading.Event())
    bot.api = lambda method, params=None, timeout=10: calls.append((method, params or {}))  # type: ignore[method-assign]
    bot._last_menu_url = "https://old.lhr.life"

    state["url"] = None
    bot.refresh_menu_button()

    assert calls, "the bot must talk to Telegram"
    method, params = calls[-1]
    assert method == "setChatMenuButton"
    assert params["menu_button"]["type"] == "default", "dead web_app URL was re-sent"
    assert bot._last_menu_url is None


def test_start_never_uses_a_cached_url():
    """A /start must resolve the URL at reply time, never reuse an old one."""
    from app.bot.telegram_bot import TelegramBot

    sent: list[dict] = []
    state = {"url": "https://fresh.lhr.life"}

    bot = TelegramBot("123456789:AAEtesttokenxxxxxxxxxxxxxxxxxxxxx",
                      proxy_url=None, url_provider=lambda: state["url"],
                      stop_event=threading.Event())
    bot.api = (lambda method, params=None, timeout=10:
               sent.append({"method": method, "params": params or {}}) or {})  # type: ignore[method-assign]
    # The URL is made up, so the liveness probe must be stubbed: what this test
    # pins is "resolve at reply time", not "is the internet up".
    bot._link_is_live = lambda url: bool(url)  # type: ignore[method-assign]

    update = {"message": {"text": "/start", "chat": {"id": 42},
                          "from": {"first_name": "تست"}}}
    bot._handle_update(update)
    assert sent[-1]["method"] == "sendMessage"
    url = sent[-1]["params"]["reply_markup"]["inline_keyboard"][0][0]["web_app"]["url"]
    assert url == "https://fresh.lhr.life"

    # Tunnel goes away between messages: a new /start must NOT repeat the old URL.
    state["url"] = None
    before = len(sent)
    bot._handle_update(update)
    new = sent[before:]
    assert len(new) == 1
    assert "reply_markup" not in new[0]["params"], "dead URL was offered to the user"


def test_dead_public_url_is_detected_and_triggers_reconnect(monkeypatch):
    """SSH alive + provider dropped the route -> "No tunnel here" must be caught.

    This is the exact real-world sequence behind the reported bug: the SSH
    process does not exit, but the public URL serves an error page. Without the
    probe the app kept advertising that URL.
    """
    runner = TunnelRunner(_config(), 1234)
    runner.url = "https://dead.lhr.life"

    # Provider drops the route: the health probe answers like localhost.run does.
    monkeypatch.setattr(runner, "_public_health_ok", lambda url: False)

    killed = {"terminated": False}
    monkeypatch.setattr(runner, "_terminate_proc",
                        lambda: killed.__setitem__("terminated", True))

    # Fake an SSH child that stays alive; the loop must stop because of the probe.
    class AliveProc:
        def wait(self, timeout=None):  # noqa: ANN001
            raise subprocess.TimeoutExpired("ssh", timeout)

        def poll(self):
            return None

    runner._proc = AliveProc()
    monkeypatch.setattr(time, "time", _fast_clock())

    runner._wait_until_dead()
    assert killed["terminated"], "dead public URL did not force a reconnect"


def test_healthy_public_url_keeps_the_tunnel(monkeypatch):
    runner = TunnelRunner(_config(), 1234)
    runner.url = "https://alive.lhr.life"
    monkeypatch.setattr(runner, "_public_health_ok", lambda url: True)
    killed = {"terminated": False}
    monkeypatch.setattr(runner, "_terminate_proc",
                        lambda: killed.__setitem__("terminated", True))

    class AliveProc:
        def wait(self, timeout=None):  # noqa: ANN001
            raise subprocess.TimeoutExpired("ssh", timeout)

        def poll(self):
            return None

    runner._proc = AliveProc()
    # Stop the loop from the inside after a couple of iterations.
    clock = _fast_clock()
    monkeypatch.setattr(time, "time", clock)
    calls = {"n": 0}
    real_health = lambda url: (calls.__setitem__("n", calls["n"] + 1), True)[1]
    monkeypatch.setattr(runner, "_public_health_ok", real_health)

    def stopper():
        while calls["n"] < 2:
            time.sleep(0.01)
        runner._stop.set()

    t = threading.Thread(target=stopper, daemon=True)
    t.start()
    runner._wait_until_dead()
    assert not killed["terminated"], "healthy tunnel was torn down"


def _fast_clock():
    """time.time replacement that advances 30s per call (keeps tests instant)."""
    state = {"t": 1000.0}

    def now():
        state["t"] += 30
        return state["t"]

    return now
