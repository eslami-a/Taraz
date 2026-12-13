"""Telegram bot: long polling, current-URL /start button, chat menu button.

Important behaviours (mirroring the proven local harness and documented boldly
in the Persian guide):
* Polling requires ``deleteWebhook`` — this **removes the bot's existing
  webhook**. Use a dedicated test bot, or re-set the webhook later.
* The tunnel URL is temporary and changes across restarts. Every new ``/start``
  links to the *current* URL; old chat buttons keep the old URL and may stop
  working. The chat menu button is refreshed whenever the tunnel reconnects.
* Only ONE poller may control the bot at a time (two pollers fight over updates
  and the bot appears to ignore commands).
* The token is never logged; API errors are sanitised.
"""

from __future__ import annotations

import json
import logging
import threading
import time
import urllib.error
import urllib.request
from typing import Any, Callable

log = logging.getLogger("taraz.bot")

WELCOME = (
    "سلام {name} 👋\n"
    "به تَراز خوش آمدید.\n"
    "با دکمهٔ زیر، مینی‌اپ را باز کنید و هزینه‌هایتان را در چند ثانیه ثبت کنید."
)
WELCOME_BUTTON = "باز کردن تَراز"
MENU_BUTTON_TEXT = "تَراز"


def _mask(text: str, token: str) -> str:
    return text.replace(token, "[hidden]") if token else text


class TelegramBot:
    def __init__(
        self,
        token: str,
        proxy_url: str | None,
        url_provider: Callable[[], str | None],
        stop_event: threading.Event,
    ) -> None:
        if not token or ":" not in token:
            raise ValueError("invalid bot token")
        self._token = token
        self._api_base = f"https://api.telegram.org/bot{token}/"
        self._proxy_url = proxy_url
        self._url_provider = url_provider
        self._stop = stop_event
        self._opener = self._build_opener()
        self._thread: threading.Thread | None = None
        self._last_menu_url: str | None = None
        self._live_cache: tuple[str, float, bool] | None = None
        self.username: str | None = None
        self.state = "idle"

    def _build_opener(self) -> urllib.request.OpenerDirector:
        handlers: list[urllib.request.BaseHandler] = []
        if self._proxy_url:
            handlers.append(urllib.request.ProxyHandler({"http": self._proxy_url,
                                                          "https": self._proxy_url}))
        else:
            handlers.append(urllib.request.ProxyHandler({}))
        return urllib.request.build_opener(*handlers)

    # ------------------------------------------------------------- liveness
    def _link_is_live(self, url: str | None) -> bool:
        """True when the mini app actually answers on `url` right now.

        status["tunnel_url"] is cleared when the tunnel is *known* to be dead,
        but detection can lag by one health interval. Sending the link in that
        window drops the user on the provider's "No tunnel here" page, which
        looks like a broken bot. One cheap GET closes that window.
        Cached for 20 s so a burst of /start presses costs one request.
        """
        if not url:
            return False
        now = time.monotonic()
        cached = self._live_cache
        if cached and cached[0] == url and (now - cached[1]) < 20.0:
            return cached[2]

        import urllib.error
        import urllib.request

        ok = False
        try:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            req = urllib.request.Request(url.rstrip("/") + "/api/health",
                                         headers={"Cache-Control": "no-store"})
            with opener.open(req, timeout=5) as resp:
                body = resp.read(2048)
                ok = resp.status == 200 and b'"app":"taraz"' in body.replace(b" ", b"")
        except (urllib.error.URLError, OSError, ValueError):
            ok = False
        self._live_cache = (url, now, ok)
        return ok

    # -------------------------------------------------------------------- api
    def api(self, method: str, payload: dict[str, Any] | None = None, timeout: int = 20) -> Any:
        request = urllib.request.Request(
            self._api_base + method,
            data=json.dumps(payload or {}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        try:
            with self._opener.open(request, timeout=timeout) as response:
                result = json.load(response)
        except urllib.error.HTTPError as exc:
            try:
                body = json.loads(exc.read().decode("utf-8", "replace"))
                desc = body.get("description", "")
            except Exception:  # noqa: BLE001
                desc = ""
            raise RuntimeError(_mask(f"Telegram {method}: HTTP {exc.code} {desc}", self._token)) from None
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise RuntimeError(_mask(f"Telegram {method}: {type(exc).__name__}", self._token)) from None
        if not result.get("ok"):
            raise RuntimeError(_mask(f"Telegram {method}: {result.get('description', 'error')}",
                                     self._token))
        return result.get("result")

    # ------------------------------------------------------------------ start
    def start(self) -> None:
        me = self.api("getMe")
        self.username = me.get("username")
        log.info("Bot connected: @%s", self.username)
        self._register_current_url(force=True)
        self.api("deleteWebhook", {"drop_pending_updates": False})
        log.info("Removed existing webhook (polling is now in control).")
        self.state = "polling"
        self._thread = threading.Thread(target=self._poll_loop, name="taraz-bot",
                                        daemon=True)
        self._thread.start()

    def refresh_menu_button(self) -> None:
        """Called by the tunnel when the URL appears, changes, or dies."""
        try:
            self._register_current_url(force=True)
        except RuntimeError as exc:
            log.warning("Menu button refresh failed: %s", exc)

    def _register_current_url(self, force: bool = False) -> None:
        url = self._url_provider()
        if not url:
            # No live tunnel: remove the menu button instead of leaving a dead
            # link that opens localhost.run's "No tunnel here" page.
            if self._last_menu_url is not None or force:
                try:
                    self.api("setChatMenuButton", {"menu_button": {"type": "default"}})
                except RuntimeError as exc:
                    log.warning("Menu button reset failed: %s", exc)
                self._last_menu_url = None
                log.info("Chat menu button cleared (no live tunnel).")
            return
        if url == self._last_menu_url and not force:
            return
        self.api("setChatMenuButton", {
            "menu_button": {"type": "web_app", "text": MENU_BUTTON_TEXT,
                            "web_app": {"url": url}},
        })
        self._last_menu_url = url
        log.info("Chat menu button points at the current tunnel URL.")

    # -------------------------------------------------------------- polling
    def _poll_loop(self) -> None:
        offset = 0
        failures = 0
        while not self._stop.is_set():
            try:
                if self._last_menu_url != self._url_provider():
                    self._register_current_url()  # clears the button when None
                updates = self.api(
                    "getUpdates",
                    {"offset": offset, "timeout": 20, "allowed_updates": ["message"]},
                    timeout=35,
                )
                failures = 0
                for update in updates or []:
                    offset = int(update["update_id"]) + 1
                    try:
                        self._handle_update(update)
                    except Exception as exc:  # noqa: BLE001 - one bad update must not stop the bot
                        log.warning("Update handling failed: %s", type(exc).__name__)
            except RuntimeError as exc:
                failures += 1
                log.warning("Polling interrupted (%s); retrying…", exc)
                self._stop.wait(min(2 * failures, 15))
            except Exception as exc:  # noqa: BLE001
                failures += 1
                log.warning("Polling error (%s); retrying…", type(exc).__name__)
                self._stop.wait(min(2 * failures, 15))
        self.state = "stopped"

    def _handle_update(self, update: dict[str, Any]) -> None:
        message = update.get("message") or {}
        text = str(message.get("text") or "")
        command = text.split(" ")[0].split("@")[0]
        if command != "/start":
            return
        chat_id = message.get("chat", {}).get("id")
        if chat_id is None:
            return
        url = self._url_provider()
        name = (message.get("from") or {}).get("first_name") or ""
        if not url or not self._link_is_live(url):
            # Tunnel not ready, or the recorded URL stopped answering: never
            # send a link that opens "No tunnel here".
            self.api("sendMessage", {
                "chat_id": chat_id,
                "text": "سرور در حال آماده شدن است؛ چند لحظهٔ دیگر دوباره /start بفرستید.",
            })
            return
        self.api("sendMessage", {
            "chat_id": chat_id,
            "text": WELCOME.format(name=name).strip(),
            "reply_markup": {
                # The URL is temporary: always re-issue it instead of linking the
                # user back to a message from a previous run (dead URL).
                "inline_keyboard": [[{"text": WELCOME_BUTTON, "web_app": {"url": url}}]]
            },
        })
        log.info("Sent /start link for chat %s (current URL)", chat_id)

    def stop(self) -> None:
        self.state = "stopped"
