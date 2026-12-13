"""Regression tests for console output and the interactive-token path.

Two real-world bugs are pinned here:

1. A bot token typed into the START.bat prompt was used by the tunnel/bot but
   never written back into ``Config``. Every login from Telegram then failed
   with ``no_bot_token`` ("توکن ربات روی سرور تنظیم نشده") even though the bot
   had connected perfectly. Users saw a lock screen for no visible reason.

2. Persian text in the console turns into garbage on Windows (legacy code page).
   Console/log output must stay English ASCII; Persian belongs to the app UI only.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PERSIAN = re.compile(r"[\u0600-\u06FF]")


# --------------------------------------------------------------- token plumbing
def test_typed_token_is_propagated_to_config(monkeypatch):
    """main() must pass a prompt-supplied token into the config used by the API."""
    from dataclasses import replace

    from app import main as main_mod
    from app.config import Config

    seen: dict[str, object] = {}

    class FakeDb:
        def __init__(self, path):
            pass

        def ensure_ready(self, migrations):
            pass

    class Stop(Exception):
        pass

    def fake_server(app):
        seen["app"] = app
        raise Stop()

    cfg = Config(root=ROOT, bot_token=None, demo_mode=False)
    monkeypatch.setattr(main_mod, "load_config", lambda: cfg)
    monkeypatch.setattr(main_mod, "setup_logging", lambda *a, **k: None)
    monkeypatch.setattr(main_mod, "_banner", lambda: "")
    monkeypatch.setattr(main_mod, "_ask_token", lambda: "123456789:AAEtesttokenxxxxxxxxxxxxxxxxxxxxx")
    monkeypatch.setattr(main_mod, "Database", FakeDb)
    monkeypatch.setattr(main_mod, "create_server", fake_server)
    monkeypatch.setattr(main_mod, "load_or_create_secret", lambda p: b"x" * 48)
    monkeypatch.setattr(main_mod, "create_backup", lambda *a, **k: None)

    secret = ROOT / "config" / "secret.toml"
    existed = secret.exists()
    try:
        main_mod.main([])
    except Stop:
        pass
    finally:
        # Default launch must NOT write the token to disk (opt-in --save-token only).
        if not existed:
            assert not secret.exists(), "token was persisted without --save-token"

    app = seen["app"]
    # The bug was that /api/auth answered 503 no_bot_token for every login.
    assert app.config.bot_token, "token from the prompt never reached the app config"
    assert app.config.bot_token.startswith("123456789:")


# ------------------------------------------------------------- console language
def test_console_output_is_ascii_english():
    """No Persian in print()/argparse help/tunnel errors that reach the console."""
    offenders: list[str] = []
    for path in (ROOT / "app").rglob("*.py"):
        if "__pycache__" in str(path):
            continue
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not PERSIAN.search(line):
                continue
            # Persian is fine in API/validation messages that travel to the browser;
            # it is not fine in console-facing constructs.
            if re.search(r"\bprint\s*\(|help=|TunnelError|restore_instructions", line):
                offenders.append(f"{path.name}:{lineno}: {line.strip()[:90]}")
    assert not offenders, "Persian on a console-facing line:\n" + "\n".join(offenders)


def test_banner_is_ascii():
    from app.main import BANNER

    assert BANNER.isascii(), "launcher banner must render on a legacy Windows code page"


def test_no_box_drawing_characters_in_console_lines():
    """Box-drawing glyphs (─═█) crash legacy Windows code pages -> ASCII only."""
    bad = []
    for path in (ROOT / "app").rglob("*.py"):
        if "__pycache__" in str(path):
            continue
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if re.search(r"\bprint\s*\(", line) and re.search(r"[─═█│┌└├┤┬┴┼]", line):
                bad.append(f"{path.name}:{lineno}")
    assert not bad, bad


def test_web_only_flag_never_starts_the_bot(monkeypatch):
    """--web-only must null the token even if one is configured."""
    from app import main as main_mod
    from app.config import Config

    class Stop(Exception):
        pass

    class FakeDb:
        def __init__(self, path):
            pass

        def ensure_ready(self, migrations):
            pass

    captured = {}

    def fake_server(app):
        captured["config"] = app.config
        raise Stop()

    cfg = Config(root=ROOT, bot_token="123456789:AAEtesttokenxxxxxxxxxxxxxxxxxxxxx")
    monkeypatch.setattr(main_mod, "load_config", lambda: cfg)
    monkeypatch.setattr(main_mod, "setup_logging", lambda *a, **k: None)
    monkeypatch.setattr(main_mod, "_banner", lambda: "")
    monkeypatch.setattr(main_mod, "Database", FakeDb)
    monkeypatch.setattr(main_mod, "create_server", fake_server)
    monkeypatch.setattr(main_mod, "load_or_create_secret", lambda p: b"x" * 48)
    monkeypatch.setattr(main_mod, "create_backup", lambda *a, **k: None)

    try:
        main_mod.main(["--web-only"])
    except Stop:
        pass
    assert captured["config"].bot_token is None


def test_restore_instructions_are_ascii():
    from pathlib import Path as P

    from app.services.backup import restore_instructions

    text = restore_instructions(P("taraz.db"))
    assert text.isascii()
    assert "taraz.db" in text
